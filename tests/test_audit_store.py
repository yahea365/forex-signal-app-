import json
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
    import app.audit_store as store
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
