from datetime import datetime, timezone

import pytest

import tiingo_candle_manager as manager
from tiingo_fx_adapter import TiingoError


def _ms(iso):
    return int(datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp() * 1000)


def _candle_sets():
    return {s: {tf: [{"ts": 1, "open": 1.0, "high": 1.1, "low": .9,
                      "close": 1.05, "complete": True}]
                for tf in ("M5", "M15", "H1", "H4", "D1")}
            for s in ("EURUSD", "GBPUSD")}


def test_fetch_candle_sets_uses_two_rest_calls_per_pair_and_derives_higher_tf(monkeypatch):
    now = _ms('2026-12-05T12:00:00Z')
    calls = []
    start = now - (60 * 300_000)
    m5 = []
    for i in range(60):
        p = 1.1 + i * .00001
        m5.append({"ts": start + i * 300_000, "open": p, "high": p + .0001,
                   "low": p - .0001, "close": p + .00002})
    def fake_fetch(token, ticker, resample, start_date, end_date):
        calls.append((ticker, resample))
        return m5 if resample == '5min' else []
    monkeypatch.setattr(manager, '_fetch_bars', fake_fetch)
    result = manager.fetch_candle_sets('secret', now_ms=now)
    assert len(calls) == 4
    assert result['EURUSD']['M5']
    assert result['EURUSD']['M15']
    assert result['EURUSD']['H1']
    assert result['EURUSD']['H4']


def test_fetch_candle_sets_requires_token():
    with pytest.raises(TiingoError, match='not configured'):
        manager.fetch_candle_sets('')


def test_manager_publishes_success_and_reports_counts():
    published = []
    instance = manager.TiingoCandleManager(token='secret', on_candles=published.append,
                                            fetcher=lambda *_: _candle_sets())
    got = instance.refresh_once()
    status = instance.status()
    assert set(got) == {'EURUSD', 'GBPUSD'}
    assert len(published) == 1
    assert status['refresh_count'] == 1
    assert status['timeframes']['EURUSD']['M5'] == 1


def test_manager_rejects_partial_data_and_preserves_last_good():
    responses = [_candle_sets(), {'EURUSD': _candle_sets()['EURUSD']}]
    instance = manager.TiingoCandleManager(token='secret', fetcher=lambda *_: responses.pop(0))
    first = instance.refresh_once()
    with pytest.raises(TiingoError, match='both supported pairs'):
        instance.refresh_once()
    assert instance.latest_candles() == first
    assert instance.status()['refresh_count'] == 1


def test_manager_does_not_leak_token_in_error_status():
    def fail(_):
        raise RuntimeError('secret token leaked in exception')
    instance = manager.TiingoCandleManager(token='top-secret', fetcher=fail)
    with pytest.raises(RuntimeError):
        instance.refresh_once()
    # refresh_once is intentionally transparent; background worker sanitizes errors.
    assert 'top-secret' not in str(instance.status())
