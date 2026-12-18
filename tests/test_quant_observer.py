from app.quant_lab.observer import (
    record_candidates, update_counterfactuals, observer_report, recalibrate,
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
    }]}}


def test_single_quote_above_target_is_mark_only_not_a_proven_tp(tmp_path):
    db=str(tmp_path/"observer.sqlite3")
    analysis=_analysis("REJECTED")
    created=1_700_000_000_000
    analysis["meta_governance"]["decisions"][0]["created_ms"]=created
    result=record_candidates(analysis,"scan-a",db)
    assert result["recorded"]==1
    now=created+60_000
    update=update_counterfactuals({"now_ms":now,"quotes":{"EURUSD":{
        "bid":1.1021,"ask":1.1022,"ts":now-1000,"source":"TEST_BID_ASK"
    }}},db)
    assert update["resolved"]==0
    assert update["marked"]==1
    report=observer_report(db)
    assert report["candidate_count"]==1
    assert report["resolved_count"]==0
    assert report["counterfactual_quality_counts"]["QUOTE_MARK_ONLY"]==1
    assert report["outcomes_by_decision"][0]["outcome"] is None
    assert report["veto_effectiveness"][0]["executable_tp_first_rate_pct"] is None


def test_single_quote_below_stop_is_mark_only_not_a_proven_sl(tmp_path):
    db=str(tmp_path/"observer.sqlite3")
    analysis=_analysis("WATCHLIST")
    created=1_700_000_000_000
    analysis["meta_governance"]["decisions"][0]["created_ms"]=created
    record_candidates(analysis,"scan-b",db)
    now=created+60_000
    update=update_counterfactuals({"now_ms":now,"quotes":{"EURUSD":{
        "bid":1.0979,"ask":1.0980,"ts":now-1000,"source":"TEST_BID_ASK"
    }}},db)
    assert update["resolved"]==0
    report=observer_report(db)
    assert report["outcomes_by_decision"][0]["outcome"] is None
    assert report["counterfactual_quality_counts"]["QUOTE_MARK_ONLY"]==1


def test_observer_calibrator_waits_for_100_resolved_candidates(tmp_path):
    db=str(tmp_path/"observer.sqlite3")
    for i in range(100):
        a=_analysis("ACCEPTED")
        a["meta_governance"]["decisions"][0]["candidate_index"]=i
        a["meta_governance"]["decisions"][0]["score"]=i/100
        record_candidates(a,f"scan-{i}",db)
    con_path=db
    import sqlite3
    con=sqlite3.connect(con_path)
    # Deterministic two-class fixture independent of candidate hash representation.
    con.execute("UPDATE observer_candidates SET outcome='TP1' WHERE rowid%2=0")
    con.execute("UPDATE observer_candidates SET outcome='SL' WHERE rowid%2=1")
    con.execute("UPDATE observer_candidates SET raw_json='{\"counterfactual_quality\":\"EXECUTABLE_BID_ASK\"}'")
    con.commit();con.close()
    result=recalibrate(db)
    assert result["state"]=="CALIBRATION_UPDATED"
    assert result["engines"][0]["samples"]==100
    assert result["execution_enabled"] is False
    assert observer_report(db)["sizing_enabled"] is False
    assert observer_report(db)["calibrator"]["state"] == "CALIBRATED_MONITORING_ONLY"


def test_observer_deduplicates_same_scan(tmp_path):
    db=str(tmp_path/"observer.sqlite3")
    first=record_candidates(_analysis(),"same-scan",db)
    second=record_candidates(_analysis(),"same-scan",db)
    assert first["recorded"]==1
    assert second["recorded"]==0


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
    assert result["resolved_by_source"]["OHLC_CANDLE_RANGE_PROXY"]==1
    report=observer_report(db)
    outcome=report["outcomes_by_decision"][0]
    assert outcome["outcome"]=="SL"
    assert outcome["avg_mfe_pips"] >= 20
    assert outcome["avg_mae_pips"] >= 20
    assert report["veto_effectiveness"][0]["executable_sl_first"]==0
    assert report["veto_effectiveness"][0]["proxy_sl_first"]==1

def test_observer_uses_cycle_timeout_for_counterfactuals_even_when_watchlisted(tmp_path):
    import sqlite3
    db = str(tmp_path / "cycle-timeouts.sqlite3")
    expected = {"SCALP": 90, "SWING": 2880, "MULTI_DAY": 10080, "REVERSAL": 240}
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



def test_observer_reports_pair_and_horizon_quality_drift_as_watchlist(tmp_path):
    import sqlite3
    db = str(tmp_path / "engine-drift.sqlite3")
    for i in range(100):
        analysis = _analysis("ACCEPTED")
        decision = analysis["meta_governance"]["decisions"][0]
        decision.update({
            "created_ms": 1_700_000_000_000 + i * 60_000,
            "engine": "CORE-SWING", "motor_id": "CORE-SWING",
            "cycle": "SWING", "symbol": "EURUSD",
        })
        assert record_candidates(analysis, f"drift-scan-{i}", db)["recorded"] == 1
    con = sqlite3.connect(db)
    con.execute("UPDATE observer_candidates SET outcome='TP1' WHERE created_ms < ?",
                (1_700_000_000_000 + 50 * 60_000,))
    con.execute("UPDATE observer_candidates SET outcome='SL' WHERE created_ms >= ?",
                (1_700_000_000_000 + 50 * 60_000,))
    con.execute("UPDATE observer_candidates SET raw_json='{\"counterfactual_quality\":\"EXECUTABLE_BID_ASK\"}'")
    con.commit()
    con.close()
    report = observer_report(db)
    drift = report["engine_drift"]
    assert len(drift) == 1
    assert drift[0]["engine"] == "CORE-SWING"
    assert drift[0]["symbol"] == "EURUSD"
    assert drift[0]["cycle"] == "SWING"
    assert drift[0]["recommended_state"] == "WATCHLIST"
    assert drift[0]["delta_tp_rate"] == -1.0
    assert drift[0]["policy"] == "ANNOTATION_ONLY_NO_AUTOMATIC_ENGINE_SWITCH_OR_ORDER"



def test_observer_ignores_unmarked_open_and_future_candles(tmp_path):
    db=str(tmp_path/"observer-closed-bars.sqlite3")
    analysis=_analysis("REJECTED")
    created=1_700_000_000_000
    analysis["meta_governance"]["decisions"][0]["created_ms"]=created
    record_candidates(analysis,"scan-closed",db)
    now=created+600_000
    bars=[
        {"ts":created+300_000,"open":1.1,"high":1.1022,"low":1.0978,"close":1.101,"complete":True},
        {"ts":created+600_000,"open":1.1,"high":1.103,"low":1.097,"close":1.102,"complete":True},
        {"ts":created+300_000,"open":1.1,"high":1.103,"low":1.097,"close":1.102},
    ]
    result=update_counterfactuals({"now_ms":now,"bars":{"EURUSD":{"M5":bars}}},db)
    assert result["resolved"]==1
    report=observer_report(db)
    assert report["counterfactual_quality_counts"]["PROXY_OHLC_NOT_EXECUTABLE_SIDE"]==1
    assert report["veto_effectiveness"][0]["executable_sl_first"]==0
    assert report["veto_effectiveness"][0]["proxy_sl_first"]==1


def test_proxy_ohlc_outcomes_never_calibrate_probability(tmp_path):
    db=str(tmp_path/"observer-proxy-calibration.sqlite3")
    for i in range(120):
        analysis=_analysis("ACCEPTED")
        analysis["meta_governance"]["decisions"][0]["candidate_index"]=i
        analysis["meta_governance"]["decisions"][0]["score"]=i/120
        record_candidates(analysis,f"proxy-{i}",db)
    import sqlite3
    con=sqlite3.connect(db)
    con.execute("UPDATE observer_candidates SET outcome='TP1' WHERE rowid%2=0")
    con.execute("UPDATE observer_candidates SET outcome='SL' WHERE rowid%2=1")
    con.execute("UPDATE observer_candidates SET raw_json='{\"counterfactual_quality\":\"PROXY_OHLC_NOT_EXECUTABLE_SIDE\"}'")
    con.commit();con.close()
    result=recalibrate(db)
    assert result["state"]=="COLLECTING"
    assert result["engines"][0]["samples"]==0
    assert result["engines"][0]["state"]=="NOT_CALIBRATED"


def test_legacy_calibrator_without_executable_provenance_is_ignored(tmp_path):
    import sqlite3
    from app.quant_lab.observer import feedback_for_engine
    db=str(tmp_path/"legacy-calibrator.sqlite3")
    record_candidates(_analysis("ACCEPTED"),"legacy-cal",db)
    con=sqlite3.connect(db)
    con.execute("""INSERT INTO observer_calibrator
        (engine,intercept,slope,sample_count,brier,fitted_ms)
        VALUES('CORE-SWING',0.0,1.0,500,0.1,1700000000000)""")
    con.commit();con.close()
    report=observer_report(db)
    feedback=feedback_for_engine("CORE-SWING",0.7,db)
    assert report["calibrator"]["state"]=="NOT_CALIBRATED"
    assert feedback["calibration_state"]=="NOT_CALIBRATED"
    assert feedback["calibrated_p_win"] is None
