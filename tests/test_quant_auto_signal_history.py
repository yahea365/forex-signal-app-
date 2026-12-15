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


def test_inverted_sell_stop_is_mirrored_without_changing_signal_direction_or_targets(tmp_path):
    db=str(tmp_path/"signals.sqlite3")
    analysis={"symbols":{"USDJPY":{"signals":[
        {"engine":"SCALP","direction":"SELL","entry":161.910,"stop_loss":161.698,
         "take_profits":[161.669,161.500],"expires_minutes":60}
    ]},"EURUSD":{"signals":[]},"GBPUSD":{"signals":[]}}}
    result=update_signal_history(analysis,{"quotes":{"USDJPY":{"bid":161.900,"ask":161.902}}},db)
    assert result["created_count"] == 1
    item=list_signal_history(path=db)["items"][0]
    assert item["direction"] == "SELL"
    assert item["entry"] == 161.910
    assert item["stop_loss"] == 162.122
    assert item["take_profits"] == [161.669,161.500]
    assert analysis["symbols"]["USDJPY"]["signals"][0]["stop_loss"] == 162.122
    assert analysis["symbols"]["USDJPY"]["signals"][0]["stop_loss_original"] == 161.698


def test_inverted_buy_stop_is_mirrored_without_changing_direction_or_targets(tmp_path):
    db=str(tmp_path/"signals.sqlite3")
    analysis={"symbols":{"EURUSD":{"signals":[
        {"engine":"REVERSAL","direction":"BUY","entry":1.07522,"stop_loss":1.08059,
         "take_profits":[1.07800,1.08000],"expires_minutes":60}
    ]},"GBPUSD":{"signals":[]}}}
    update_signal_history(analysis,{"quotes":{"EURUSD":{"bid":1.07520,"ask":1.07522}}},db)
    item=list_signal_history(path=db)["items"][0]
    assert item["direction"] == "BUY"
    assert item["stop_loss"] == 1.06985
    assert item["take_profits"] == [1.07800,1.08000]


def test_exit_committee_cannot_move_stop_across_entry(tmp_path, monkeypatch):
    import app.quant_lab.exit_committee as committee
    db=str(tmp_path/"signals.sqlite3")
    analysis={"symbols":{"USDJPY":{"signals":[
        {"engine":"SCALP","direction":"SELL","entry":161.910,"stop_loss":162.122,
         "take_profits":[161.669],"expires_minutes":60}
    ]}}}
    update_signal_history(analysis,{"quotes":{"USDJPY":{"bid":161.900,"ask":161.902}}},db)
    monkeypatch.setattr(committee,"evaluate_exit_committee",lambda *a,**k:{
        "version":"test","state":"UPDATE","action":"HOLD",
        "components":{"atr_chandelier":{"candidate_stop":161.700}},
        "execution_enabled":False,"broker_order_sent":False})
    update_signal_history({"symbols":{}},{"quotes":{"USDJPY":{"bid":161.900,"ask":161.902}},"bars":{"USDJPY":{}}},db)
    item=list_signal_history(path=db)["items"][0]
    assert item["stop_loss"] == 162.122


def test_legacy_false_sl_is_repaired_and_quarantined_not_counted_as_loss(tmp_path):
    import sqlite3
    db=str(tmp_path/"signals.sqlite3")
    analysis={"symbols":{"USDJPY":{"signals":[
        {"engine":"SCALP","direction":"SELL","entry":161.910,"stop_loss":162.122,
         "take_profits":[161.669],"expires_minutes":60}
    ]}}}
    update_signal_history(analysis,{"quotes":{"USDJPY":{"bid":161.900,"ask":161.902}}},db)
    con=sqlite3.connect(db)
    con.execute("UPDATE signals SET stop_loss=161.698,status='SL',reason='حد ضرر لمس شد'")
    con.execute("DELETE FROM schema_migrations WHERE version='directional_stop_loss_v1'")
    con.commit(); con.close()
    history=list_signal_history(path=db)
    item=history["items"][0]
    assert item["stop_loss"] == 162.122
    assert item["status"] == "INVALID_SL_QUARANTINED"
    assert history["engine_stats"][0]["stop_losses"] == 0


def test_new_signal_without_stop_loss_is_not_published(tmp_path):
    db=str(tmp_path/"signals.sqlite3")
    analysis={"symbols":{"EURUSD":{"signals":[
        {"engine":"SCALP","direction":"BUY","entry":1.1000,
         "take_profits":[1.1020],"expires_minutes":60}
    ]},"GBPUSD":{"signals":[]}}}
    result=update_signal_history(analysis,_snapshot(),db)
    assert result["created_count"] == 0
    assert list_signal_history(path=db)["total"] == 0


def test_open_signal_without_repairable_stop_is_quarantined(tmp_path):
    import sqlite3
    db=str(tmp_path/"signals.sqlite3")
    update_signal_history(_analysis(),_snapshot(),db)
    con=sqlite3.connect(db)
    con.execute("UPDATE signals SET stop_loss=NULL")
    con.commit()
    con.close()
    update_signal_history({"symbols":{"EURUSD":{"signals":[]},"GBPUSD":{"signals":[]}}},_snapshot(),db)
    item=list_signal_history(path=db)["items"][0]
    assert item["status"] == "INVALID_SL_QUARANTINED"
    assert item["stop_loss"] is None


def _fallback_bars():
    return {"EURUSD":{"M15":[
        {"open":1.1000,"high":1.1010,"low":1.0990,"close":1.1000}
        for _ in range(24)
    ]}}


def test_missing_stop_uses_candle_atr_fallback_without_dropping_candidate(tmp_path):
    db=str(tmp_path/"signals.sqlite3")
    analysis={"symbols":{"EURUSD":{"signals":[
        {"engine":"SCALP","cycle":"SCALP","direction":"BUY","entry":1.1000,
         "stop_loss":None,"take_profits":[1.1020],"expires_minutes":60}
    ]},"GBPUSD":{"signals":[]}}}
    result=update_signal_history(analysis,{"quotes":_snapshot()["quotes"],"bars":_fallback_bars()},db)
    assert result["created_count"] == 1
    signal=analysis["symbols"]["EURUSD"]["signals"][0]
    assert signal["stop_loss"] < signal["entry"]
    assert signal["stop_loss_repair_method"] == "TIMEFRAME_ATR_STRUCTURAL_FALLBACK"
    item=list_signal_history(path=db)["items"][0]
    assert item["status"] == "OPEN"
    assert item["stop_loss"] < item["entry"]


def test_active_signal_missing_stop_is_rebuilt_from_valid_candles(tmp_path):
    import sqlite3
    db=str(tmp_path/"signals.sqlite3")
    update_signal_history(_analysis(),_snapshot(),db)
    con=sqlite3.connect(db)
    con.execute("UPDATE signals SET stop_loss=NULL")
    con.commit(); con.close()
    update_signal_history({"symbols":{}},{"quotes":_snapshot()["quotes"],"bars":_fallback_bars()},db)
    item=list_signal_history(path=db)["items"][0]
    assert item["status"] == "OPEN"
    assert item["stop_loss"] < item["entry"]


def test_malformed_stop_payload_uses_candle_fallback_instead_of_dropping_candidate(tmp_path):
    db=str(tmp_path/"signals.sqlite3")
    analysis={"symbols":{"EURUSD":{"signals":[
        {"engine":"SCALP","cycle":"SCALP","direction":"SELL","entry":1.1000,
         "stop_loss":"not-a-price","take_profits":[1.0980],"expires_minutes":60}
    ]}}}
    update_signal_history(analysis,{"bars":_fallback_bars()},db)
    signal=analysis["symbols"]["EURUSD"]["signals"][0]
    assert signal["stop_loss"] > signal["entry"]
    assert signal["stop_loss_repair_method"] == "TIMEFRAME_ATR_STRUCTURAL_FALLBACK"
    assert list_signal_history(path=db)["total"] == 1
