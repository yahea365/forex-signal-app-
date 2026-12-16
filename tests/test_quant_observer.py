from app.quant_lab.observer import (
    record_candidates, update_counterfactuals, observer_report, recalibrate, feedback_for_engine,
)


def _analysis(decision="REJECTED"):
    return {"meta_governance":{"decisions":[{
        "symbol":"EURUSD","candidate_index":0,"motor_id":"CORE-SWING",
        "engine":"SWING","cycle":"SWING","direction":"BUY",
        "entry":1.1000,"stop_loss":1.0980,
        "take_profits":[1.1020,1.1040,1.1060],
        "decision":decision,"reason_codes":["HIGH_MODEL_UNCERTAINTY"],
        "uncertainty":0.63,"regime":"TREND","beta":-1.0,"score":0.7,
        "created_ms":1_000_000,"expires_minutes":1440,
        "origin_candle_ts_ms":900_000,"origin_timeframe":"H4",
    }]}}


def test_observer_records_rejected_candidate_and_counterfactual_tp(tmp_path):
    db=str(tmp_path/"observer.sqlite3")
    result=record_candidates(_analysis("REJECTED"),"scan-a",db)
    assert result["recorded"]==1
    # BUY exits at Bid; a move through TP1 resolves the rejected candidate counterfactually.
    update=update_counterfactuals({"now_ms":1_000_060,"quotes":{"EURUSD":{"bid":1.1021,"ask":1.1022}}},db)
    assert update["resolved"]==1
    report=observer_report(db)
    assert report["candidate_count"]==1
    assert report["resolved_count"]==1
    row=report["outcomes_by_decision"][0]
    assert row["decision"]=="REJECTED"
    assert row["outcome"]=="TP1"
    assert report["veto_effectiveness"][0]["reason"]=="HIGH_MODEL_UNCERTAINTY"
    assert report["veto_effectiveness"][0]["tp_first"]==1


def test_observer_uses_conservative_stop_when_quote_crosses_stop(tmp_path):
    db=str(tmp_path/"observer.sqlite3")
    record_candidates(_analysis("WATCHLIST"),"scan-b",db)
    update_counterfactuals({"now_ms":1_000_060,"quotes":{"EURUSD":{"bid":1.0979,"ask":1.0980}}},db)
    report=observer_report(db)
    assert report["outcomes_by_decision"][0]["outcome"]=="SL"


def test_observer_calibrator_waits_for_100_resolved_candidates(tmp_path):
    db=str(tmp_path/"observer.sqlite3")
    for i in range(100):
        a=_analysis("ACCEPTED")
        a["meta_governance"]["decisions"][0]["candidate_index"]=i
        a["meta_governance"]["decisions"][0]["origin_candle_ts_ms"]=900_000+i*14_400_000
        a["meta_governance"]["decisions"][0]["score"]=i/100
        record_candidates(a,f"scan-{i}",db)
    con_path=db
    import sqlite3
    con=sqlite3.connect(con_path)
    # Deterministic two-class fixture independent of candidate hash representation.
    con.execute("UPDATE observer_candidates SET outcome='TP1' WHERE rowid%2=0")
    con.execute("UPDATE observer_candidates SET outcome='SL' WHERE rowid%2=1")
    con.commit();con.close()
    result=recalibrate(db)
    assert result["state"]=="CALIBRATION_UPDATED"
    assert result["engines"][0]["samples"]==100
    assert result["execution_enabled"] is False
    assert observer_report(db)["sizing_enabled"] is False


def test_observer_deduplicates_same_opportunity_across_scans(tmp_path):
    db=str(tmp_path/"observer.sqlite3")
    first=record_candidates(_analysis(),"scan-one",db)
    changed=_analysis()
    decision=changed["meta_governance"]["decisions"][0]
    # Quote/entry and scan signature can move while the source-candle setup is unchanged.
    decision["entry"] += 0.00005
    decision["stop_loss"] += 0.00005
    decision["take_profits"] = [value + 0.00005 for value in decision["take_profits"]]
    second=record_candidates(changed,"scan-two",db)
    assert first["recorded"]==1
    assert second["recorded"]==0


def test_observer_keeps_distinct_entry_levels_in_same_source_candle(tmp_path):
    db=str(tmp_path/"observer.sqlite3")
    first=record_candidates(_analysis(),"scan-one",db)
    changed=_analysis()
    decision=changed["meta_governance"]["decisions"][0]
    # A materially different entry level is a distinct setup even when
    # stop and target distances are unchanged.
    decision["entry"] += 0.0010
    decision["stop_loss"] += 0.0010
    decision["take_profits"] = [value + 0.0010 for value in decision["take_profits"]]
    second=record_candidates(changed,"scan-two",db)
    assert first["recorded"]==1
    assert second["recorded"]==1


def test_observer_records_a_new_opportunity_on_a_new_source_candle(tmp_path):
    db=str(tmp_path/"observer.sqlite3")
    first=record_candidates(_analysis(),"scan-one",db)
    changed=_analysis()
    changed["meta_governance"]["decisions"][0]["origin_candle_ts_ms"] += 14_400_000
    second=record_candidates(changed,"scan-two",db)
    assert first["recorded"]==1
    assert second["recorded"]==1


def test_observer_report_api_reads_the_signal_database(monkeypatch, tmp_path):
    monkeypatch.setenv("ELIA_QUANT_SIGNAL_DB", str(tmp_path / "observer-api.sqlite3"))
    from app.quant_lab.api import quant_observer_report
    result = quant_observer_report()
    assert result["state"] == "COLLECTING"
    assert result["candidate_count"] == 0
    assert result["execution_enabled"] is False


def test_observer_uses_candle_ranges_and_stop_wins_same_bar(tmp_path):
    db=str(tmp_path/"observer-candles.sqlite3")
    analysis=_analysis("REJECTED")
    created=1_700_000_000_000
    analysis["meta_governance"]["decisions"][0]["created_ms"]=created
    record_candidates(analysis,"scan-candle",db)
    bar={"ts":created+300_000,"open":1.1000,"high":1.1022,
         "low":1.0978,"close":1.1010,"complete":True}
    result=update_counterfactuals({
        "now_ms":created+600_000,
        "bars":{"EURUSD":{"M5":[bar]}},
        "quotes":{"EURUSD":{"bid":1.1010,"ask":1.1011}},
    },db)
    assert result["resolved"]==1
    assert result["resolved_by_source"]["OHLC_CANDLE_RANGE"]==1
    report=observer_report(db)
    outcome=report["outcomes_by_decision"][0]
    assert outcome["outcome"]=="SL"
    assert outcome["avg_mfe_pips"] >= 20
    assert outcome["avg_mae_pips"] >= 20
    assert report["veto_effectiveness"][0]["sl_first"]==1

def test_observer_uses_cycle_timeout_for_counterfactuals_even_when_watchlisted(tmp_path):
    import sqlite3
    db = str(tmp_path / "cycle-timeouts.sqlite3")
    expected = {"SCALP": 90, "SWING": 2880, "MULTI_DAY": 10080}
    created = 1_700_000_000_000
    for i, (cycle, minutes) in enumerate(expected.items()):
        analysis = _analysis("WATCHLIST")
        decision = analysis["meta_governance"]["decisions"][0]
        decision["cycle"] = cycle
        decision["created_ms"] = created
        decision.pop("expires_minutes", None)
        assert record_candidates(analysis, f"cycle-{cycle}", db)["recorded"] == 1
    con = sqlite3.connect(db)
    rows = con.execute("SELECT cycle, expiry_ms-created_ms FROM observer_candidates").fetchall()
    con.close()
    assert {cycle: delta // 60000 for cycle, delta in rows} == expected



def test_observer_report_and_engine_feedback_include_expired_veto_outcomes(tmp_path):
    import sqlite3
    db=str(tmp_path/"expired-report.sqlite3")
    record_candidates(_analysis("REJECTED"),"expired-scan",db)
    con=sqlite3.connect(db)
    con.execute("UPDATE observer_candidates SET outcome='EXPIRED'")
    con.commit()
    con.close()
    report=observer_report(db)
    assert report["meta_controller_performance"][0]["expired"] == 1
    assert report["veto_effectiveness"][0]["expired"] == 1
    feedback=feedback_for_engine("CORE-SWING",path=db)
    assert feedback["historical_outcomes_by_decision"][0]["expired"] == 1
    assert feedback["historical_veto_effectiveness"][0]["expired"] == 1


def test_origin_candle_reference_uses_last_fully_closed_horizon_bar():
    from app.quant_lab.meta_controller import _origin_candle_reference
    base=1_700_000_000_000
    snapshot={"bars":{"EURUSD":{"H4":[
        {"ts":base,"open":1.1,"high":1.101,"low":1.099,"close":1.1005,"complete":True},
        {"ts":base+14_400_000,"open":1.1005,"high":1.102,"low":1.100,"close":1.101,"complete":True},
    ]}}}
    # The first H4 bar is closed; the second has not yet reached its close time.
    assert _origin_candle_reference(snapshot,"EURUSD","MULTI_DAY",base+14_400_000+1000) == (base,"H4")
