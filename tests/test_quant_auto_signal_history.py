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


def test_history_reports_all_four_signal_families_separately(tmp_path):
    db = str(tmp_path / "four-families.sqlite3")
    signals = []
    for family in ("SCALP", "SWING", "MULTI_DAY", "REVERSAL"):
        signals.append({
            "engine": family, "cycle": family, "direction": "BUY",
            "entry": 1.1000, "stop_loss": 1.0980,
            "take_profits": [1.1020, 1.1040, 1.1060],
            "expires_minutes": 1440,
        })
    analysis = {"symbols": {"EURUSD": {"signals": signals}}}
    created = update_signal_history(analysis, _snapshot(), db)
    assert created["created_count"] == 4

    empty_analysis = {"symbols": {"EURUSD": {"signals": []}}}
    update_signal_history(empty_analysis, _snapshot(1.0979), db)
    history = list_signal_history(path=db)
    by_family = {item["cycle"]: item for item in history["signal_family_stats"]}
    assert set(by_family) == {"SCALP", "SWING", "MULTI_DAY", "REVERSAL"}
    for family in by_family.values():
        assert family["total"] == 1
        assert family["stop_losses"] == 1
        assert family["tp1_hit_rate_pct"] == 0.0
        assert family["gross_directional_win_rate_pct"] == 0.0
        assert family["gross_win_rate_includes_costs"] is False
        assert family["gross_sample_sufficiency"] == "INSUFFICIENT_SAMPLE"
        assert family["sample_sufficiency"] == "INSUFFICIENT_SAMPLE"
        assert family["win_rate_is_calibrated"] is False


def test_history_archives_shadow_market_context_without_changing_signal_levels(tmp_path):
    db = str(tmp_path / "shadow-history.sqlite3")
    signal = {
        "id": "shadow-signal-1", "engine": "SWING", "cycle": "SWING",
        "direction": "BUY", "entry": 1.1000, "stop_loss": 1.0980,
        "take_profits": [1.1040], "expires_minutes": 1440,
    }
    analysis = {"symbols": {"EURUSD": {
        "signals": [signal],
        "market_structure_shadow": {
            "candidate_reviews": [{
                "signal_id": "shadow-signal-1", "cycle": "SWING",
                "direction": "BUY", "analysis_timeframes": ["H1", "H4"],
                "primary_phase": "PULLBACK",
                "structural_stop_candidate": 1.0970,
                "signal_modified": False,
            }],
            "opportunity_scan": [{
                "cycle": "SWING", "candidate_count": 1,
                "is_live_signal": False, "is_filter": False,
            }],
        },
    }}}
    created = update_signal_history(analysis, _snapshot(), db)
    assert created["created_count"] == 1
    archived = list_signal_history(path=db)["items"][0]
    assert archived["market_structure_shadow"]["primary_phase"] == "PULLBACK"
    assert archived["market_structure_opportunity"]["candidate_count"] == 1
    assert archived["stop_loss"] == 1.0980
    assert archived["take_profits"] == [1.1040]
    assert signal["stop_loss"] == 1.0980
