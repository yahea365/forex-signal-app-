from __future__ import annotations

import app.quant_lab.auto_signal_history as history


def test_open_signal_is_not_expired_by_elapsed_time(tmp_path, monkeypatch):
    db = str(tmp_path / "signals.sqlite3")
    now_seconds = [1_700_000_000]
    monkeypatch.setattr(history.time, "time", lambda: now_seconds[0])
    monkeypatch.setattr(
        "app.quant_lab.exit_committee.evaluate_exit_committee",
        lambda *args, **kwargs: {
            "version": "test",
            "state": "HOLD",
            "action": "HOLD",
            "components": {},
            "execution_enabled": False,
            "broker_order_sent": False,
            "can_close_position": False,
        },
    )

    analysis = {
        "symbols": {
            "EURUSD": {
                "signals": [{
                    "direction": "BUY",
                    "entry": 1.1000,
                    "stop_loss": 1.0900,
                    "take_profits": [1.1100, 1.1200, 1.1300],
                    "cycle": "SCALP",
                    "engine": "CORE-SCALP",
                }]
            }
        }
    }
    snapshot = {
        "quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}},
        "bars": {"EURUSD": {}},
    }

    created = history.update_signal_history(analysis, snapshot, path=db)
    assert created["created_count"] == 1

    # Advance far beyond any former UI validity window and the observer's
    # 192-hour counterfactual horizon. No TP, SL, or structural invalidation occurs.
    now_seconds[0] += 365 * 24 * 60 * 60
    history.update_signal_history({}, snapshot, path=db)

    result = history.list_signal_history(path=db)
    assert result["open"] == 1
    assert result["items"][0]["status"] == "OPEN"
