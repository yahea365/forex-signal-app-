import json
import time
from datetime import datetime, timezone
from audit_store import record_scan, get_signal_history, get_scan_history


def test_signal_event_is_deduplicated_but_every_scan_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv('FX_APP_DB_PATH', str(tmp_path / 'history.sqlite3'))
    result = {
        'generated_at_ms': 1_700_000_000_000,
        'summary': {'signals': 1, 'waiting': 3},
        'symbols': {'EURUSD': {'SCALP': {
            'status': 'SIGNAL', 'side': 'BUY', 'score': 82, 'entry': 1.1,
            'stop_loss': 1.098, 'take_profits': [1.102, 1.104, 1.106]
        }}}
    }
    first = record_scan(result, '2026-12-05T10:00:00+00:00')
    second = record_scan(result, '2026-12-05T10:01:00+00:00')
    assert first['new_signal_events'] == 1
    assert second['new_signal_events'] == 0
    assert get_signal_history()['count'] == 1
    assert get_scan_history()['count'] == 2


def test_same_setup_is_not_duplicated_when_live_quote_moves(tmp_path, monkeypatch):
    import audit_store as store
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "signals.sqlite3"))
    first = {"generated_at_ms": 1000, "strategy_version": "signal-engine-v2.1",
             "summary": {"signals": 1, "waiting": 3},
             "symbols": {"EURUSD": {"SCALP": {
                 "status": "SIGNAL", "signal_id": "EURUSD:SCALP:BUY:900000",
                 "side": "BUY", "score": 80, "entry": 1.1000,
                 "stop_loss": 1.0985, "take_profits": [1.1015, 1.1030, 1.1045]}}}}
    second = {"generated_at_ms": 2000, "strategy_version": "signal-engine-v2.1",
              "summary": {"signals": 1, "waiting": 3},
              "symbols": {"EURUSD": {"SCALP": {
                  "status": "SIGNAL", "signal_id": "EURUSD:SCALP:BUY:900000",
                  "side": "BUY", "score": 80, "entry": 1.1002,
                  "stop_loss": 1.0987, "take_profits": [1.1017, 1.1032, 1.1047]}}}}
    assert store.record_scan(first, "2026-12-08T10:00:00+00:00")["new_signal_events"] == 1
    assert store.record_scan(second, "2026-12-08T10:01:00+00:00")["new_signal_events"] == 0
    assert store.get_signal_history()["count"] == 1



def test_signal_lifecycle_ignores_forming_candles_and_resolves_closed_tp(tmp_path, monkeypatch):
    from audit_store import review_signal_outcomes
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "lifecycle.sqlite3"))
    now_ms = int(time.time() * 1000)
    signal_ts = now_ms - 300_000
    signal = {
        "generated_at_ms": signal_ts,
        "summary": {"signals": 1, "waiting": 7},
        "symbols": {"EURUSD": {"SCALP": {
            "status": "SIGNAL", "signal_id": "paper-eurusd-scalp-1000",
            "signal_candle_ts_ms": signal_ts, "side": "BUY", "score": 80,
            "entry": 1.1000, "stop_loss": 1.0980,
            "take_profits": [1.1020, 1.1040, 1.1060],
        }}},
    }
    record_scan(signal, datetime.fromtimestamp(signal_ts / 1000, tz=timezone.utc).isoformat())
    snapshot = {
        "bars": {"EURUSD": {"M5": [
            {"ts": signal_ts + 60_000, "open": 1.1000, "high": 1.1040, "low": 1.0990,
             "close": 1.1030, "complete": False},
            {"ts": signal_ts + 120_000, "open": 1.1000, "high": 1.1015, "low": 1.0995,
             "close": 1.1010, "complete": True},
        ]}},
        "quotes": {},
    }
    review_signal_outcomes(snapshot)
    first = get_signal_history()["items"][0]["lifecycle"]
    assert first["status"] == "ACTIVE"  # the forming candle's TP touch was ignored

    snapshot["bars"]["EURUSD"]["M5"].append(
        {"ts": signal_ts + 180_000, "open": 1.1010, "high": 1.1025, "low": 1.1005,
         "close": 1.1022, "complete": True}
    )
    review_signal_outcomes(snapshot)
    second = get_signal_history()["items"][0]["lifecycle"]
    assert second["status"] == "TP1_HIT"
    assert second["target_hits"] == [1]
