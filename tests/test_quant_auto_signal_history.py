from app.quant_lab.auto_signal_history import update_signal_history, list_signal_history

def _analysis(entry=1.1000):
    return {"symbols":{"EURUSD":{"signals":[
        {"engine":"SCALP","direction":"BUY","entry":entry,"stop_loss":1.0980,
         "take_profits":[1.1020],"expires_minutes":60}
    ]},"GBPUSD":{"signals":[]}}}

def _snapshot(bid=1.1000):
    return {"quotes":{"EURUSD":{"bid":bid,"ask":bid+0.0001}}}

def test_history_persists_and_deduplicates_tick_drift(tmp_path):
    db=str(tmp_path/"signals.sqlite3")
    first=update_signal_history(_analysis(),_snapshot(),db)
    assert first["created_count"] == 1
    second=update_signal_history(_analysis(1.1001),_snapshot(),db)
    assert second["created_count"] == 0
    history=list_signal_history(path=db)
    assert history["total"] == 1
    assert history["open"] == 1

def test_history_tracks_take_profit_using_executable_bid(tmp_path):
    db=str(tmp_path/"signals.sqlite3")
    update_signal_history(_analysis(),_snapshot(),db)
    update_signal_history({"symbols":{"EURUSD":{"signals":[]},"GBPUSD":{"signals":[]}}},_snapshot(1.1021),db)
    history=list_signal_history(path=db)
    assert history["items"][0]["status"] == "TP1_DONE"
    assert history["open"] == 0

def test_scan_history_is_persistent_and_deduplicated(tmp_path):
    from app.quant_lab.auto_signal_history import record_scan, list_scan_history
    db=str(tmp_path/"signals.sqlite3")
    analysis={"status":"SIGNALS","symbols":{"EURUSD":{"signals":[{"direction":"BUY"}]},"GBPUSD":{"signals":[]}},"eight_core":{"summary":{"active":8}}}
    snapshot={"quotes":{"EURUSD":{"bid":1.1,"ask":1.1001}}}
    first=record_scan(analysis,snapshot,"sig-1",db)
    second=record_scan(analysis,snapshot,"sig-1",db)
    history=list_scan_history(path=db)
    assert first["recorded"] is True
    assert second["recorded"] is False
    assert history["total"] == 1
    assert history["items"][0]["signal_count"] == 1


def test_history_reports_independent_motor_outcomes_and_provenance(tmp_path):
    db = str(tmp_path / "motors.sqlite3")
    analysis = {"symbols": {"EURUSD": {"signals": [
        {"engine": "MULTI_DAY", "cycle": "MULTI_DAY", "source": "QUANT_FX_MOE",
         "model_version": "elia-quant-fx-moe-v1.0", "direction": "BUY",
         "entry": 1.1000, "stop_loss": 1.0980,
         "take_profits": [1.1010, 1.1020, 1.1030], "expires_minutes": 7200},
        {"engine": "SCALP", "cycle": "SCALP", "direction": "SELL",
         "entry": 1.1000, "stop_loss": 1.1010,
         "take_profits": [1.0980, 1.0970, 1.0960], "expires_minutes": 60},
    ]}, "GBPUSD": {"signals": []}}}
    update_signal_history(analysis, _snapshot(1.1000), db)
    update_signal_history({"symbols": {"EURUSD": {"signals": []}, "GBPUSD": {"signals": []}}},
                          {"quotes": {"EURUSD": {"bid": 1.1035, "ask": 1.1036}}}, db)
    history = list_signal_history(path=db)
    stats = {row["motor_id"]: row for row in history["engine_stats"]}
    assert stats["Q-MOE"]["tp3_completed"] == 1
    assert stats["Q-MOE"]["tp3_completion_rate_pct"] == 100.0
    assert stats["SCALP"]["stop_losses"] == 1
    moe_item = next(row for row in history["items"] if row["motor_id"] == "Q-MOE")
    assert moe_item["source"] == "QUANT_FX_MOE"
    assert moe_item["model_version"] == "elia-quant-fx-moe-v1.0"
