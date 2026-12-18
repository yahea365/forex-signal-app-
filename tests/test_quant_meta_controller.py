from app.quant_lab.meta_controller import apply_meta_controller


def _sig(direction="BUY", entry=1.1000, stop=1.0980, targets=None):
    return {"direction": direction, "cycle": "SCALP", "engine": "CORE",
            "entry": entry, "stop_loss": stop,
            "take_profits": targets or ([1.1020, 1.1040, 1.1060] if direction == "BUY"
                                        else [1.0980, 1.0960, 1.0940])}


def test_invalid_stop_is_vetoed_and_preserved_in_decisions():
    symbols = {"EURUSD": {"signals": [_sig(stop=1.1010)]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000)
    assert result["summary"]["vetoed"] == 1
    assert symbols["EURUSD"]["signals"] == []
    assert result["decisions"][0]["reason_codes"] == ["INVALID_STOP"]


def test_news_context_does_not_create_blanket_veto(tmp_path):
    from app.quant_lab.auto_signal_history import record_signal_decisions, list_signal_history
    signal = _sig()
    signal["governance"] = {"warnings": ["UNRESOLVED_HIGH_IMPACT_RELEASE"]}
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000)
    assert result["summary"]["watchlist"] == 0
    assert result["summary"]["review"] == 1
    assert result["decisions"][0]["decision"] == "REVIEW"
    assert "UNRESOLVED_HIGH_IMPACT_RELEASE" in result["decisions"][0]["reason_codes"]
    assert len(symbols["EURUSD"]["signals"]) == 1
    db = str(tmp_path / "post-release-review.sqlite3")
    ledger = record_signal_decisions({"meta_governance": result, "symbols": symbols},
                                     "post-release-scan", db)
    assert ledger["recorded"] == 1
    events = list_signal_history(path=db)["events"]
    assert any(event["event"] == "META_REVIEW" for event in events)


def test_hidden_self_hedge_is_visible_advisory_and_does_not_veto_promotion():
    buy = _sig("BUY", 1.07929, 1.0780, [1.0810, 1.0820, 1.0830])
    sell = _sig("SELL", 1.07924, 1.0800, [1.0780, 1.0770, 1.0760])
    for signal, motor in ((buy, "CORE-SWING"), (sell, "CORE-MULTI_DAY")):
        signal.update({"score": 3.9, "uncertainty": 0.1, "session_ok": True,
                       "contributing_engines": ["CORE-SWING", "CORE-MULTI_DAY"],
                       "motor_id": motor})
    symbols = {"EURUSD": {"signals": [buy, sell]}}
    result = apply_meta_controller(symbols, {"quotes": {
        "EURUSD": {"bid": 1.07920, "ask": 1.07925}
    }}, 1000)
    assert result["summary"]["vetoed"] == 0
    assert result["summary"]["review"] == 0
    assert len(symbols["EURUSD"]["signals"]) == 2
    assert {x["meta_decision"]["state"] for x in symbols["EURUSD"]["signals"]} == {"ACTIVE"}
    assert all("HIDDEN_SELF_HEDGE_WITHIN_SPREAD_REVIEW" in x["meta_decision"]["reason_codes"]
               for x in symbols["EURUSD"]["signals"])
    assert all(x["promotion"]["status"] == "ACTIVE" for x in symbols["EURUSD"]["signals"])
    assert all(x["risk_governance"]["risk_budget_multiplier"] == 0.5
               for x in symbols["EURUSD"]["signals"])
    assert all("HIDDEN_SELF_HEDGE_WITHIN_SPREAD_REVIEW" in x["risk_governance"]["soft_vetoes"]
               for x in symbols["EURUSD"]["signals"])
    assert result["summary"].get("active", 0) == 2


def test_signal_ledger_persists_vetoed_and_accepted_candidates(tmp_path):
    from app.quant_lab.auto_signal_history import record_signal_decisions, list_signal_history
    analysis = {"meta_governance": {"decisions": [
        {"symbol": "EURUSD", "candidate_index": 0, "motor_id": "CORE-SCALP",
         "direction": "BUY", "entry": 1.1, "decision": "VETOED",
         "reason_codes": ["INVALID_STOP"]},
        {"symbol": "GBPUSD", "candidate_index": 1, "motor_id": "Q-MOE",
         "direction": "SELL", "entry": 1.25, "decision": "ACCEPTED",
         "reason_codes": []},
    ]}, "symbols": {"EURUSD": {"blocked_reasons": ["INSUFFICIENT_M5_HISTORY"]}}}
    db = str(tmp_path / "ledger.sqlite3")
    result = record_signal_decisions(analysis, "scan-001", db)
    assert result["recorded"] == 2
    assert result["vetoed"] == 1
    assert result["engine_blocked_recorded"] == 1
    history = list_signal_history(path=db)
    assert {event["event"] for event in history["events"]} == {"VETOED", "META_ACCEPTED", "ENGINE_BLOCKED"}


def test_uncertainty_above_point_six_is_retained_for_review_not_discarded():
    signal = _sig()
    signal["uncertainty"] = 0.63
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000, prior_signals={})
    assert result["summary"]["vetoed"] == 0
    assert result["summary"]["review"] == 1
    assert len(symbols["EURUSD"]["signals"]) == 1
    assert result["decisions"][0]["decision"] == "REVIEW"
    assert "HIGH_MODEL_UNCERTAINTY_REVIEW" in result["decisions"][0]["reason_codes"]
    assert result["execution_enabled"] is False


def test_news_pending_and_anti_chasing_remain_visible_as_advisory():
    signal = _sig("SELL", 1.07643, 1.0780, [1.0740, 1.0720, 1.0700])
    signal["governance"] = {"warnings": ["UNRESOLVED_HIGH_IMPACT_RELEASE"]}
    symbols = {"EURUSD": {"signals": [signal]}}
    prior = {"EURUSD": [{"direction": "SELL", "entry": 1.07924, "created_ms": 1000}]}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000, prior_signals=prior)
    assert result["summary"]["watchlist"] == 0
    assert result["decisions"][0]["decision"] == "REVIEW"
    assert "ANTI_CHASING_ENTRY_REVIEW" in result["decisions"][0]["reason_codes"]
    assert "UNRESOLVED_HIGH_IMPACT_RELEASE" in result["decisions"][0]["reason_codes"]


def test_mtf_session_and_news_context_are_advisory_not_signal_vetoes(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {})
    now_ms = int(__import__("time").time() * 1000)
    signal = _sig()
    signal.update({
        "score": 3.8, "uncertainty": 0.1, "session_ok": True,
        "contributing_engines": ["CORE-SWING", "CORE-MULTI_DAY"],
        "motor_id": "CORE-SWING",
        "governance": {"warnings": [
            "LOW_LIQUIDITY_SESSION", "STRONG_MTF_OPPOSITION",
            "UNRESOLVED_HIGH_IMPACT_RELEASE",
        ]},
    })
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, now_ms, prior_signals={})
    kept = symbols["EURUSD"]["signals"][0]
    assert result["summary"]["active"] == 1
    assert kept["meta_decision"]["state"] == "ACTIVE"
    assert set(kept["risk_governance"]["soft_vetoes"]) >= {
        "LOW_LIQUIDITY_SESSION", "STRONG_MTF_OPPOSITION",
        "UNRESOLVED_HIGH_IMPACT_RELEASE",
    }
    assert kept["risk_governance"]["risk_budget_multiplier"] == 0.5
    assert result["execution_enabled"] is False


def test_dead_volatility_is_advisory_but_extreme_volatility_stays_manual_review(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {})
    now_ms = int(__import__("time").time() * 1000)
    dead = _sig()
    dead.update({
        "score": 3.8, "uncertainty": 0.1, "session_ok": True,
        "contributing_engines": ["CORE-SWING", "CORE-MULTI_DAY"],
        "motor_id": "CORE-SWING",
        "governance": {"warnings": ["VOLATILITY_DEAD_SCALP_REVIEW"]},
        "risk_governance": {"risk_budget_multiplier": 0.5},
    })
    dead_result = {"EURUSD": {"signals": [dead]}}
    result = apply_meta_controller(dead_result, {"quotes": {}}, now_ms, prior_signals={})
    assert result["summary"]["active"] == 1
    assert dead["meta_decision"]["state"] == "ACTIVE"
    assert dead["risk_governance"]["risk_budget_multiplier"] == 0.5

    extreme = _sig()
    extreme.update({
        "score": 3.8, "uncertainty": 0.1, "session_ok": True,
        "contributing_engines": ["CORE-SWING", "CORE-MULTI_DAY"],
        "motor_id": "CORE-SWING",
        "governance": {"warnings": ["VOLATILITY_EXTREME_MANUAL_REVIEW"]},
        "risk_governance": {"risk_budget_multiplier": 0.25},
    })
    extreme_result = {"EURUSD": {"signals": [extreme]}}
    result = apply_meta_controller(extreme_result, {"quotes": {}}, now_ms, prior_signals={})
    assert result["summary"].get("active", 0) == 0
    assert extreme["meta_decision"]["state"] == "WATCHLIST"
    assert extreme["risk_governance"]["risk_budget_multiplier"] == 0.25


def test_beta_extreme_halves_risk_budget_without_execution():
    signal = _sig()
    signal["beta"] = -1.0
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000, prior_signals={})
    assert symbols["EURUSD"]["signals"][0]["risk_governance"]["risk_budget_multiplier"] == 0.5
    assert "REGIME_EXTREME" in result["decisions"][0]["reason_codes"]
    assert result["execution_enabled"] is False


def test_eurusd_and_gbpusd_sell_share_one_usd_strength_thesis():
    symbols = {"EURUSD": {"signals": [_sig("SELL")]},
               "GBPUSD": {"signals": [_sig("SELL", 1.2500, 1.2520, [1.2480, 1.2460, 1.2440])]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000, prior_signals={})
    assert result["summary"]["independent_thesis_count"] == 1
    assert result["theses"][0]["thesis_id"] == "USD_STRENGTH"
    assert result["theses"][0]["risk_budget_units"] == 1


def test_meta_controller_preserves_upstream_router_volatility_budget():
    signal = _sig()
    signal["risk_governance"] = {
        "risk_budget_multiplier": 0.35,
        "regime_weight": 0.7,
        "volatility_multiplier": 0.5,
        "execution_enabled": False,
    }
    symbols = {"EURUSD": {"signals": [signal]}}
    apply_meta_controller(symbols, {"quotes": {}}, 1000, prior_signals={})
    governed = symbols["EURUSD"]["signals"][0]["risk_governance"]
    assert governed["risk_budget_multiplier"] == 0.35
    assert governed["regime_weight"] == 0.7
    assert governed["volatility_multiplier"] == 0.5
    assert governed["execution_enabled"] is False


def test_excessive_non_hard_veto_becomes_soft_annotation(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {
        "UNRESOLVED_HIGH_IMPACT_RELEASE": {
            "status": "DISABLED", "pct": 0.75, "cap_pct": 0.40,
        }
    })
    signal = _sig()
    signal["governance"] = {"warnings": ["UNRESOLVED_HIGH_IMPACT_RELEASE"]}
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000, prior_signals={})
    assert result["summary"]["watchlist"] == 0
    assert result["summary"]["accepted"] == 1
    kept = symbols["EURUSD"]["signals"][0]
    assert kept["risk_governance"]["risk_budget_multiplier"] == 0.5
    assert kept["risk_governance"]["veto_policy"] == "DISABLED"
    assert "UNRESOLVED_HIGH_IMPACT_RELEASE_DISABLED" in kept["meta_decision"]["reason_codes"]
    assert kept["meta_decision"]["state"] == "ACCEPTED"
    assert result["execution_enabled"] is False



def test_closed_session_is_advisory_and_does_not_prevent_promotion(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {})
    signal = _sig()
    signal.update({
        "score": 3.8, "uncertainty": 0.1, "session_ok": False,
        "contributing_engines": ["CORE-SWING", "CORE-MULTI_DAY"],
        "motor_id": "CORE-SWING",
    })
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000, prior_signals={})
    assert result["summary"]["active"] == 1
    assert signal["meta_decision"]["state"] == "ACTIVE"
    assert signal["promotion"]["checks"]["session_context_open"] is False
    assert signal["promotion"]["advisory"] == ["SESSION_CONTEXT_CLOSED"]
    assert "session_context_open" not in signal["promotion"]["failed"]
    assert result["execution_enabled"] is False

def test_core_scalp_is_not_a_blanket_quarantine_and_counts_as_corroboration(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {})
    now_ms = int(__import__("time").time() * 1000)
    scalp = _sig("BUY", 1.1000, 1.0980, [1.1020, 1.1040, 1.1060])
    swing = _sig("BUY", 1.1001, 1.0970, [1.1040, 1.1080, 1.1120])
    for signal, engine in ((scalp, "CORE-SCALP"), (swing, "CORE-SWING")):
        signal.update({"score": 3.8, "uncertainty": 0.1,
                       "contributing_engines": ["CORE-SCALP", "CORE-SWING"],
                       "motor_id": engine})
    symbols = {"EURUSD": {"signals": [scalp, swing]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, now_ms, prior_signals={})
    assert result["summary"].get("active", 0) == 2
    by_motor = {x["motor_id"]: x for x in result["decisions"]}
    assert by_motor["CORE-SCALP"]["decision"] == "ACTIVE"
    assert by_motor["CORE-SWING"]["decision"] == "ACTIVE"
    kept_swing = next(x for x in symbols["EURUSD"]["signals"] if x["motor_id"] == "CORE-SWING")
    assert "CORE-SCALP" in kept_swing["promotion"]["confirmed_engines"]
    assert result["execution_enabled"] is False


def test_soft_anti_chasing_veto_does_not_block_promotion(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {
        "ANTI_CHASING_ENTRY": {"status": "DISABLED", "pct": 0.92}
    })
    now_ms = int(__import__("time").time() * 1000)
    signal = _sig("BUY", 1.1020, 1.1000, [1.1040, 1.1060, 1.1080])
    signal.update({"score": 3.8, "uncertainty": 0.1, "session_ok": True,
                   "contributing_engines": ["CORE-SWING", "CORE-MULTI_DAY"],
                   "motor_id": "CORE-SWING"})
    prior = {"EURUSD": [{"direction": "BUY", "entry": 1.1000,
                         "created_ms": now_ms - 60_000}]}
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, now_ms, prior_signals=prior)
    assert result["summary"]["active"] == 1
    kept = symbols["EURUSD"]["signals"][0]
    assert kept["meta_decision"]["state"] == "ACTIVE"
    assert kept["risk_governance"]["risk_budget_multiplier"] == 0.5
    assert "ANTI_CHASING_ENTRY" in kept["risk_governance"]["soft_vetoes"]


def test_post_release_news_warning_alone_does_not_prevent_active_promotion(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {})
    now_ms = int(__import__("time").time() * 1000)
    signal = _sig()
    signal.update({
        "score": 3.8,
        "uncertainty": 0.1,
        "session_ok": True,
        "contributing_engines": ["CORE-SWING", "CORE-MULTI_DAY"],
        "motor_id": "CORE-SWING",
        "governance": {"warnings": ["UNRESOLVED_HIGH_IMPACT_RELEASE"]},
    })
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, now_ms, prior_signals={})
    assert result["summary"]["active"] == 1
    kept = symbols["EURUSD"]["signals"][0]
    assert kept["meta_decision"]["state"] == "ACTIVE"
    assert "UNRESOLVED_HIGH_IMPACT_RELEASE" in kept["meta_decision"]["reason_codes"]
    assert kept["promotion"]["status"] == "ACTIVE"
    assert result["execution_enabled"] is False

def test_regime_engine_mismatch_is_counterfactual_only_not_a_gate(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {})
    signal = _sig()
    signal["governance"] = {"warnings": ["REGIME_ENGINE_MISMATCH"]}
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000, prior_signals={})
    decision = result["decisions"][0]
    assert decision["decision"] == "ACCEPTED"
    assert "REGIME_ENGINE_MISMATCH_COUNTERFACTUAL_ONLY" in decision["reason_codes"]
    assert signal["counterfactual_only_vetoes"] == ["REGIME_ENGINE_MISMATCH"]
    assert signal["risk_governance"]["risk_budget_multiplier"] == 1.0


def test_core_scalp_without_promotion_evidence_remains_visible_without_quarantine():
    signal = _sig()
    signal["motor_id"] = "CORE-SCALP"
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000, prior_signals={})
    decision = result["decisions"][0]
    assert decision["decision"] == "ACCEPTED"
    assert "CORE_SCALP_QUARANTINE" not in decision["reason_codes"]
    assert signal["promotion"]["status"] == "WATCHLIST"
    assert "score_ok" in signal["promotion"]["checks"]



def test_d1_and_dxy_context_conflicts_are_advisory_not_vetoes(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {})
    signal=_sig()
    signal.update({"score":3.8,"uncertainty":0.1,"session_ok":True,
                   "contributing_engines":["CORE-SWING","CORE-MULTI_DAY"],
                   "motor_id":"CORE-SWING",
                   "governance":{"warnings":["D1_STRONGLY_OPPOSED","DXY_CONTEXT_CONFLICT"]}})
    symbols={"EURUSD":{"signals":[signal]}}
    result=apply_meta_controller(symbols,{"quotes":{}},
        int(__import__("time").time()*1000),prior_signals={})
    kept=symbols["EURUSD"]["signals"][0]
    assert kept["meta_decision"]["state"]=="ACTIVE"
    assert result["summary"]["active"]==1
    assert kept["risk_governance"]["risk_budget_multiplier"]==0.5
    assert {"D1_STRONGLY_OPPOSED","DXY_CONTEXT_CONFLICT"}.issubset(
        set(kept["risk_governance"]["soft_vetoes"]))


def test_upcoming_high_impact_news_warning_does_not_veto_technical_candidate(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {})
    signal = _sig()
    signal.update({"score": 3.8, "uncertainty": 0.1, "session_ok": True,
                   "contributing_engines": ["CORE-SCALP", "CORE-SWING"],
                   "governance": {"warnings": ["HIGH_IMPACT_NEWS_UPCOMING_REVIEW"]}})
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}},
        int(__import__("time").time()*1000), prior_signals={})
    kept = symbols["EURUSD"]["signals"][0]
    assert kept["meta_decision"]["state"] == "ACTIVE"
    assert result["summary"]["active"] == 1
    assert kept["risk_governance"]["risk_budget_multiplier"] == 0.5
    assert "HIGH_IMPACT_NEWS_UPCOMING_REVIEW" in kept["risk_governance"]["soft_vetoes"]


def test_every_retained_signal_has_explicit_no_execution_contract():
    signals = [_sig(), _sig("SELL", 1.1000, 1.1020, [1.0980, 1.0960, 1.0940])]
    symbols = {"EURUSD": {"signals": signals}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000, prior_signals={})
    retained = symbols["EURUSD"]["signals"]
    assert retained
    assert all(item.get("execution_enabled") is False for item in retained)
    assert all(item["meta_decision"].get("execution_enabled") is False for item in retained)
    assert result["execution_enabled"] is False


def test_swing_and_multi_day_promotion_are_permissive_and_independent_from_scalp(monkeypatch):
    from app.quant_lab.meta_controller import _promotion_rule_for_signal
    scalp = _promotion_rule_for_signal({"cycle": "SCALP"})
    swing = _promotion_rule_for_signal({"cycle": "SWING"})
    multi = _promotion_rule_for_signal({"cycle": "MULTI_DAY"})
    assert scalp.score_threshold == 3.50
    assert scalp.uncertainty_max == 0.50
    assert scalp.require_corroboration is True
    assert swing.score_threshold == 2.30
    assert swing.uncertainty_max == 0.75
    assert swing.require_corroboration is False
    assert multi.score_threshold == 2.30
    assert multi.require_corroboration is False

    monkeypatch.setenv("ELIA_QUANT_SWING_ACTIVE_SCORE_THRESHOLD", "2.0")
    monkeypatch.setenv("ELIA_QUANT_SWING_REQUIRE_CORROBORATION", "true")
    monkeypatch.setenv("ELIA_QUANT_MULTI_DAY_ACTIVE_SCORE_THRESHOLD", "2.8")
    assert _promotion_rule_for_signal({"cycle": "SWING"}).score_threshold == 2.0
    assert _promotion_rule_for_signal({"cycle": "SWING"}).require_corroboration is True
    assert _promotion_rule_for_signal({"cycle": "MULTI_DAY"}).score_threshold == 2.8
    # Tuning one horizon does not change the other or the existing Scalp rule.
    assert _promotion_rule_for_signal({"cycle": "SCALP"}).score_threshold == 3.50


def test_single_moe_swing_candidate_can_become_active_without_changing_scalp(monkeypatch):
    from app.quant_lab.quality_governance import VetoBalancer
    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {})
    signal = _sig()
    signal.update({
        "cycle": "SWING", "engine": "SWING", "motor_id": "Q-MOE",
        "score": 2.4, "uncertainty": 0.70, "session_ok": True,
        "contributing_engines": [],
    })
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1_800_000_000_000, prior_signals={})
    assert result["summary"]["active"] == 1
    assert signal["meta_decision"]["state"] == "ACTIVE"
    assert signal["promotion"]["score_threshold"] == 2.30
    assert signal["promotion"]["checks"]["corroboration_ok"] is True
    assert signal["promotion"]["confirmed_engines"] == []
    assert signal["execution_enabled"] is False



def _seed_executable_reversal_outcomes(db, count):
    import json
    import sqlite3
    from app.quant_lab.observer import _connect

    con = _connect(db)
    try:
        offset = con.execute("SELECT COUNT(*) FROM observer_candidates WHERE engine='CORE-REVERSAL'").fetchone()[0]
        for index in range(count):
            sequence = offset + index
            con.execute(
                """INSERT INTO observer_candidates
                   (candidate_id, scan_signature, created_ms, symbol, cycle, engine,
                    direction, entry, stop_loss, take_profits_json, decision,
                    reason_codes_json, engines_available_json, outcome, outcome_price,
                    outcome_at_ms, mfe_pips, mae_pips, expiry_ms, raw_json)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (f"reversal-{sequence}", f"reversal-scan-{sequence}", 1_700_000_000_000 + sequence,
                 "EURUSD", "REVERSAL", "CORE-REVERSAL", "BUY", 1.1000, 1.0980,
                 json.dumps([1.1020, 1.1040, 1.1060]), "WATCHLIST", "[]", "{}",
                 "TP1" if index % 2 == 0 else "SL", 1.1020 if index % 2 == 0 else 1.0980,
                 1_700_000_000_100 + sequence, 20.0, 20.0, 1_700_000_240_000,
                 json.dumps({"counterfactual_quality": "EXECUTABLE_BID_ASK"}))
            )
        con.commit()
    finally:
        con.close()


def test_reversal_stays_watchlist_until_50_executable_resolved_outcomes(monkeypatch, tmp_path):
    from app.quant_lab.quality_governance import VetoBalancer

    monkeypatch.setattr(VetoBalancer, "check_veto_health", lambda self, now=None: {})
    db = str(tmp_path / "reversal-promotion.sqlite3")
    monkeypatch.setenv("ELIA_QUANT_SIGNAL_DB", db)

    _seed_executable_reversal_outcomes(db, 49)
    signal = _sig()
    signal.update({
        "cycle": "REVERSAL", "engine": "REVERSAL", "motor_id": "CORE-REVERSAL",
        "score": 4.0, "uncertainty": 0.1, "session_ok": True,
        "contributing_engines": ["CORE-REVERSAL", "CORE-SWING"],
    })
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1_800_000_000_000, prior_signals={})
    assert result["summary"]["watchlist"] == 1
    assert signal["reversal_engine_status"]["resolved_samples"] == 49
    assert signal["meta_decision"]["state"] == "WATCHLIST"
    assert "REVERSAL_PENDING_50_RESOLVED_SAMPLES" in signal["meta_decision"]["reason_codes"]

    _seed_executable_reversal_outcomes(db, 1)
    next_signal = _sig()
    next_signal.update({
        "cycle": "REVERSAL", "engine": "REVERSAL", "motor_id": "CORE-REVERSAL",
        "score": 4.0, "uncertainty": 0.1, "session_ok": True,
        "contributing_engines": ["CORE-REVERSAL", "CORE-SWING"],
    })
    next_symbols = {"EURUSD": {"signals": [next_signal]}}
    next_result = apply_meta_controller(
        next_symbols, {"quotes": {}}, 1_800_000_000_001, prior_signals={}
    )
    assert next_signal["reversal_engine_status"]["resolved_samples"] == 50
    assert next_signal["reversal_engine_status"]["state"] == "SHADOW_EVALUATION_READY"
    assert "REVERSAL_PENDING_50_RESOLVED_SAMPLES" not in next_signal["meta_decision"]["reason_codes"]
    assert next_result["execution_enabled"] is False
