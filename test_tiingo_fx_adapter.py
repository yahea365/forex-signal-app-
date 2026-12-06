from datetime import datetime, timezone

import pytest

import tiingo_fx_adapter as adapter


def ms(iso):
    return int(datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp() * 1000)


def test_parse_time_requires_explicit_timezone():
    assert adapter._parse_time('2026-12-05T12:00:00Z') == ms('2026-12-05T12:00:00Z')
    with pytest.raises(adapter.TiingoError):
        adapter._parse_time('2026-12-05T12:00:00')


def test_quote_parser_requires_bid_ask_and_timestamp(monkeypatch):
    now = '2026-12-05T12:00:00Z'
    monkeypatch.setattr(adapter, '_http_json', lambda *_: [
        {'ticker': 'eurusd', 'bidPrice': 1.08, 'askPrice': 1.08005, 'quoteTimestamp': now},
        {'ticker': 'gbpusd', 'bidPrice': 1.27, 'askPrice': 1.27008, 'quoteTimestamp': now},
    ])
    got = adapter.fetch_quotes('not-a-real-token')
    assert got['EURUSD']['bid'] == 1.08
    assert got['GBPUSD']['ask'] == 1.27008
    assert got['EURUSD']['source'] == adapter.SOURCE


def test_quote_parser_rejects_missing_pair(monkeypatch):
    monkeypatch.setattr(adapter, '_http_json', lambda *_: [
        {'ticker': 'eurusd', 'bidPrice': 1.08, 'askPrice': 1.08005,
         'quoteTimestamp': '2026-12-05T12:00:00Z'}
    ])
    with pytest.raises(adapter.TiingoError, match='GBPUSD'):
        adapter.fetch_quotes('x')


def test_aggregation_only_emits_full_contiguous_closed_buckets():
    start = ms('2026-12-05T10:00:00Z')
    rows = []
    for i in range(6):
        price = 1.1 + i * 0.0001
        rows.append({'ts': start + i * 300_000, 'open': price,
                     'high': price + 0.0002, 'low': price - 0.0002,
                     'close': price + 0.00005})
    got = adapter._aggregate(rows, 'M5', 'M15', start + 30 * 60_000)
    assert len(got) == 2
    assert got[0]['ts'] == start
    assert got[0]['open'] == rows[0]['open']
    assert got[0]['close'] == rows[2]['close']
    assert got[0]['high'] == max(r['high'] for r in rows[:3])
    assert got[0]['complete'] is True


def test_aggregation_does_not_fill_missing_candles():
    start = ms('2026-12-05T10:00:00Z')
    rows = []
    for i in (0, 1, 3):
        p = 1.1 + i * 0.0001
        rows.append({'ts': start + i * 300_000, 'open': p,
                     'high': p + .0002, 'low': p - .0002, 'close': p})
    assert adapter._aggregate(rows, 'M5', 'M15', start + 20 * 60_000) == []


def test_snapshot_never_claims_dxy_or_news_available(monkeypatch):
    now_ms = ms('2026-12-05T12:00:00Z')
    monkeypatch.setattr(adapter, 'fetch_quotes', lambda token: {
        s: {'bid': 1.0, 'ask': 1.0001, 'ts': now_ms, 'source': adapter.SOURCE}
        for s in adapter.SYMBOLS
    })
    monkeypatch.setattr(adapter, '_fetch_bars', lambda *args: [])
    snapshot = adapter.build_snapshot('test-token', now_ms=now_ms)
    assert snapshot['provider_status']['complete_for_signals'] is False
    assert snapshot['dxy']['trend'] == 'UNKNOWN'
    assert snapshot['news']['status'] == 'unknown'
    assert set(snapshot['bars']) == {'EURUSD', 'GBPUSD'}


def test_token_is_required():
    with pytest.raises(adapter.TiingoError, match='not configured'):
        adapter.build_snapshot('')


def test_websocket_subscription_uses_documented_fx_service():
    msg = adapter.websocket_subscribe_message('secret-token')
    assert msg['eventName'] == 'subscribe'
    assert msg['eventData']['service'] == 'fx'
    assert msg['eventData']['thresholdLevel'] == 5
    assert msg['eventData']['authToken'] == 'secret-token'


def test_websocket_quote_message_normalizes_bid_ask():
    message = {
        'service': 'fx', 'messageType': 'A',
        'data': ['Q', 'eurusd', '2026-12-05T12:00:00Z', 100, 1.08,
                 1.080025, 100, 1.08005]
    }
    got = adapter.parse_websocket_message(__import__('json').dumps(message))
    assert got['EURUSD']['bid'] == 1.08
    assert got['EURUSD']['ask'] == 1.08005


def test_websocket_heartbeat_and_unrelated_pair_are_ignored():
    assert adapter.parse_websocket_message('{"messageType":"H"}') == {}
    message = {'service': 'fx', 'messageType': 'A',
               'data': ['Q', 'usdjpy', '2026-12-05T12:00:00Z', 1, 150, 150.1, 1, 150.2]}
    assert adapter.parse_websocket_message(__import__('json').dumps(message)) == {}
