from app.quant_lab.auto_signal_history import update_signal_history, list_signal_history


def test_engine_ids_and_research_observers_survive_live_history(tmp_path):
    db = str(tmp_path / "signals.sqlite3")
    observers = [
        {"motor_id": "HMM-SWING", "role": "REGIME_OBSERVER", "status": "READY"},
        {"motor_id": "FM-CANDLE", "role": "CANDLE_STRUCTURE_OBSERVER", "status": "WATCH"},
        {"motor_id": "NEWS-IMPACT", "role": "ECONOMIC_EVENT_OBSERVER", "status": "RESEARCH_ONLY"},
        {"motor_id": "SHADOW-QUALITY", "role": "SIGNAL_QUALITY_OBSERVER", "status": "READY"},
    ]
    analysis = {"symbols": {"EURUSD": {"signals": [
        {"symbol": "EURUSD", "cycle": "SCALP", "engine": "SCALP",
         "motor_id": "CORE-SCALP", "direction": "BUY", "entry": 1.1,
         "stop_loss": 1.099, "take_profits": [1.101, 1.102, 1.103],
         "expires_minutes": 60, "motor_observers": observers},
        {"symbol": "EURUSD", "cycle": "SWING", "engine": "SWING",
         "source": "QUANT_FX_MOE", "model_version": "elia-quant-fx-moe-v1.0",
         "motor_id": "Q-MOE", "direction": "SELL", "entry": 1.1,
         "stop_loss": 1.102, "take_profits": [1.098, 1.096, 1.094],
         "expires_minutes": 1440, "motor_observers": observers},
    ]}}}
    update_signal_history(analysis, {"quotes": {}}, path=db)
    history = list_signal_history(path=db)
    ids = {row["motor_id"] for row in history["items"]}
    assert ids == {"CORE-SCALP", "Q-MOE"}
    core = next(row for row in history["items"] if row["motor_id"] == "CORE-SCALP")
    assert [row["motor_id"] for row in core["motor_observers"]] == [
        "HMM-SWING", "FM-CANDLE", "NEWS-IMPACT", "SHADOW-QUALITY"
    ]
    stats = {row["motor_id"]: row for row in history["engine_stats"]}
    assert stats["CORE-SCALP"]["total"] == 1
    assert stats["Q-MOE"]["total"] == 1
    assert history["execution_enabled"] is False
