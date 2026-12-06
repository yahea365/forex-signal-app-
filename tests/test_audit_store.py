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
