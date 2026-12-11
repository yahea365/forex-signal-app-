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


def test_history_projection_compacts_exit_details_without_losing_card_fields():
    from app.quant_lab.auto_signal_history import _compact_committee_payload
    details = {
        "version": "exit-v2", "action": "EXIT_NOW", "action_label_fa": "خروج",
        "score": 5, "severity": "high", "news_priority": True,
        "manual_execution_required": True, "internal_debug_dump": {"huge": list(range(5000))},
        "components": {
            "hurst": {"value": 0.62, "state": "READY", "series": list(range(5000))},
            "ou": {"z_score": -2.1, "state": "READY", "samples": list(range(5000))},
            "divergence": {"confirmed_timeframes": 2, "state": "READY"},
            "atr_chandelier": {"candidate_stop": 1.0990, "state": "READY", "history": list(range(5000))},
        },
    }
    compact = _compact_committee_payload(details)
    assert compact["action"] == "EXIT_NOW"
    assert compact["score"] == 5
    assert compact["components"]["hurst"]["value"] == 0.62
    assert compact["components"]["ou"]["z_score"] == -2.1
    assert compact["components"]["divergence"]["confirmed_timeframes"] == 2
    assert compact["components"]["atr_chandelier"]["candidate_stop"] == 1.0990
    assert "internal_debug_dump" not in compact
    assert len(str(compact)) < 1000


def test_history_projection_preserves_engine_block_reasons():
    from app.quant_lab.auto_signal_history import _compact_committee_payload
    compact = _compact_committee_payload({
        "motor_id": "CORE-ENGINE", "decision": "WAIT",
        "reason_codes": ["NO_VALID_SETUP"], "candidate_available": False,
    })
    assert compact["motor_id"] == "CORE-ENGINE"
    assert compact["decision"] == "WAIT"
    assert compact["reason_codes"] == ["NO_VALID_SETUP"]
