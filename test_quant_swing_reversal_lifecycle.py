import tempfile
from pathlib import Path

from app.quant_lab.auto_signal_history import update_signal_history, list_signal_history


def _signal(direction="BUY", confirmed=False, engine="SWING"):
    entry = 1.1000
    return {
        "cycle": "SWING", "engine": engine, "direction": direction,
        "entry": entry, "stop_loss": entry - 0.005 if direction == "BUY" else entry + 0.005,
        "take_profits": [entry + 0.006, entry + 0.010, entry + 0.014]
            if direction == "BUY" else [entry - 0.006, entry - 0.010, entry - 0.014],
        "expires_minutes": 10080,
        "reversal_confirmation": {"watch": True, "confirmed": confirmed,
                                  "checks": {"h1_h4_aligned": confirmed,
                                             "h1_structure_break": confirmed}},
    }


def _snapshot():
    return {"quotes": {"EURUSD": {"bid": 1.1010, "ask": 1.1012}}}


def test_opposite_swing_first_warns_and_keeps_old_signal_open():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "history.sqlite3")
        first = update_signal_history(
            {"symbols": {"EURUSD": {"signals": [_signal("BUY")]}}}, _snapshot(), db
        )
        assert first["created_count"] == 1

        opposite = update_signal_history(
            {"symbols": {"EURUSD": {"signals": [_signal("SELL", confirmed=False, engine="MOE_SWING")]}}},
            _snapshot(), db
        )
        assert opposite["created_count"] == 0
        assert opposite["reversal_alert_count"] == 1
        history = list_signal_history(path=db)
        assert history["open"] == 1
        assert history["items"][0]["direction"] == "BUY"
        assert history["items"][0]["status"] == "OPEN"
        assert history["events"][0]["event"] == "REVERSAL_WATCH"


def test_confirmed_reversal_invalidates_old_before_creating_opposite():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "history.sqlite3")
        update_signal_history(
            {"symbols": {"EURUSD": {"signals": [_signal("BUY")]}}}, _snapshot(), db
        )
        result = update_signal_history(
            {"symbols": {"EURUSD": {"signals": [_signal("SELL", confirmed=True, engine="MOE_SWING")]}}},
            _snapshot(), db
        )
        assert result["created_count"] == 1
        assert any(x["status"] == "INVALIDATED" for x in result["transitions"])
        history = list_signal_history(path=db)
        assert history["open"] == 1
        assert history["items"][0]["direction"] == "SELL"
        assert history["items"][0]["status"] == "OPEN"
        assert history["events"][0]["event"] == "REVERSAL_CONFIRMED"
