import json
import sqlite3
import time

from app.quant_lab.quality_governance import (
    VetoBalancer, PromotionRule, DirectionDiagnostic, PairEngineCheck,
    dedupe_signals, format_score, SignalResolver,
)


def _observer_db(path, rows):
    con = sqlite3.connect(path)
    con.execute("""CREATE TABLE observer_candidates(
        candidate_id TEXT, created_ms INTEGER, symbol TEXT, cycle TEXT, engine TEXT,
        direction TEXT, entry REAL, stop_loss REAL, take_profits_json TEXT,
        decision TEXT, reason_codes_json TEXT, outcome TEXT, mfe_pips REAL, mae_pips REAL
    )""")
    now = int(time.time() * 1000)
    for i, decision, reasons, direction, engine in rows:
        con.execute(
            "INSERT INTO observer_candidates VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (str(i), now, "EURUSD", "SCALP", engine, direction, 1.1, 1.09,
             json.dumps([1.11]), decision, json.dumps(reasons), None, 0.0, 0.0)
        )
    con.commit()
    con.close()


def test_veto_balancer_softens_excessive_non_hard_veto(tmp_path):
    db = str(tmp_path / "observer.sqlite3")
    rows = [(i, "WATCHLIST", ["ANTI_CHASING_ENTRY"], "SELL", "CORE") for i in range(5)]
    rows += [(i + 10, "ACCEPTED", [], "BUY", "CORE") for i in range(5)]
    _observer_db(db, rows)
    health = VetoBalancer(path=db).check_veto_health()
    assert health["ANTI_CHASING_ENTRY"]["status"] == "SOFT_MODE"
    assert health["ANTI_CHASING_ENTRY"]["pct"] == 0.5


def test_promotion_requires_all_gates_and_corroboration():
    rule = PromotionRule(score_threshold=3.5, uncertainty_max=0.5)
    signal = {"score": 3.8, "uncertainty": 0.2,
              "contributing_engines": ["MOTOR_A", "MOTOR_B"]}
    result = rule.evaluate(signal, {"session_ok": True, "gates_blocked": False})
    assert result["status"] == "ACTIVE"
    closed_session = rule.evaluate(signal, {"session_ok": False, "gates_blocked": False})
    assert closed_session["status"] == "ACTIVE"
    assert closed_session["checks"]["session_context_open"] is False
    assert closed_session["advisory"] == ["SESSION_CONTEXT_CLOSED"]
    assert "session_context_open" not in closed_session["failed"]


def test_direction_diagnostic_flags_one_sided_generation(tmp_path):
    db = str(tmp_path / "observer.sqlite3")
    rows = [(i, "REJECTED", [], "SELL", "CORE") for i in range(10)]
    _observer_db(db, rows)
    result = DirectionDiagnostic(path=db).check()
    assert result["status"] == "BUG_ALL_SELL_SUSPECTED"


def test_pair_engine_check_reports_missing_pair_without_inventing_signals():
    result = PairEngineCheck().verify_all_pairs({"symbols": {
        "EURUSD": {"signals": [{"engine": "MOTOR_A", "direction": "BUY"}]}
    }})
    assert result["EURUSD"]["engines"] == {"MOTOR_A": 1}
    assert result["USDJPY"]["state"] == "NO_PAIR_OUTPUT"


def test_dedupe_collapses_same_setup_but_preserves_distinct_engine_markers():
    rows = [
        {"symbol": "EURUSD", "direction": "SELL", "entry": 1.1, "pip_size": 0.0001,
         "engine": "A", "created_ms": 1000},
        {"symbol": "EURUSD", "direction": "SELL", "entry": 1.10005, "pip_size": 0.0001,
         "engine": "A", "created_ms": 2000},
        {"symbol": "EURUSD", "direction": "SELL", "entry": 1.1, "pip_size": 0.0001,
         "engine": "B", "created_ms": 1500},
    ]
    result = dedupe_signals(rows, 15)
    assert len(result) == 1
    assert result[0]["created_ms"] == 2000
    assert set(result[0]["contributing_engines"]) == {"A", "B"}


def test_score_formatter_does_not_call_raw_score_probability():
    result = format_score(3.79)
    assert result["confidence_pct"] is None
    assert result["is_probability"] is False
    assert "مقیاس تأییدنشده" in result["display"]


def test_counterfactual_resolver_reports_rejected_and_watchlist_separately(tmp_path):
    db = str(tmp_path / "observer.sqlite3")
    rows = [
        (1, "REJECTED", ["ANTI_CHASING_ENTRY"], "SELL", "CORE"),
        (2, "WATCHLIST", ["UNRESOLVED_HIGH_IMPACT_RELEASE"], "BUY", "CORE"),
    ]
    _observer_db(db, rows)
    report = SignalResolver(path=db).counterfactual_full_report()
    assert report == {}


def test_promotion_accepts_directional_negative_sell_score():
    rule = PromotionRule(score_threshold=3.5, uncertainty_max=0.5)
    signal = {"direction": "SELL", "score": -3.8, "uncertainty": 0.2,
              "contributing_engines": ["MOTOR_A", "MOTOR_B"]}
    result = rule.evaluate(signal, {"session_ok": True, "gates_blocked": False})
    assert result["status"] == "ACTIVE"
    assert result["checks"]["score_ok"] is True


def test_promotion_does_not_count_waiting_observers_as_corroboration():
    rule = PromotionRule()
    signal = {"score": 4.0, "uncertainty": 0.2, "motor_observers": [
        {"motor_id": "CORE", "status": "SIGNAL"},
        {"motor_id": "CNN-BiLSTM", "status": "WAIT"},
        {"motor_id": "XGBoost", "status": "NOT_TRAINED_OR_NOT_VALIDATED"},
    ]}
    result = rule.evaluate(signal, {"session_ok": True, "gates_blocked": False})
    assert result["status"] == "WATCHLIST"
    assert result["checks"]["corroboration_ok"] is False


def test_dedupe_sliding_window_catches_boundary_and_seconds_timestamp():
    rows = [
        {"symbol": "EURUSD", "direction": "BUY", "entry": 1.1,
         "motor_id": "CORE", "timestamp": 1800000000},
        {"symbol": "EURUSD", "direction": "BUY", "entry": 1.10002,
         "motor_id": "CORE", "timestamp": 1800000840},
        {"symbol": "EURUSD", "direction": "BUY", "entry": 1.1,
         "motor_id": "Q-MOE", "timestamp": 1800000300},
    ]
    result = dedupe_signals(rows, 15)
    assert len(result) == 1
    assert set(result[0]["contributing_engines"]) == {"CORE", "Q-MOE"}


def test_veto_balancer_disables_excessive_soft_veto_but_never_hard_veto(tmp_path):
    db = str(tmp_path / "observer.sqlite3")
    rows = [(i, "WATCHLIST", ["LOW_LIQUIDITY_SESSION"], "BUY", "CORE") for i in range(20)]
    rows += [(i + 20, "ACCEPTED", [], "SELL", "CORE") for i in range(3)]
    rows += [(i + 40, "REJECTED", ["INVALID_PRICE_DATA"], "BUY", "CORE") for i in range(10)]
    _observer_db(db, rows)
    health = VetoBalancer(path=db).check_veto_health()
    assert health["LOW_LIQUIDITY_SESSION"]["status"] == "DISABLED"
    assert health["INVALID_PRICE_DATA"]["status"] == "HARD_VETO"


def test_pending_resolver_decodes_levels_and_marks_expired(tmp_path, monkeypatch):
    db = str(tmp_path / "observer.sqlite3")
    _observer_db(db, [(1, "WATCHLIST", ["ANTI_CHASING_ENTRY"], "BUY", "CORE")])
    now = int(time.time() * 1000)
    con = sqlite3.connect(db)
    con.execute("ALTER TABLE observer_candidates ADD COLUMN expiry_ms INTEGER")
    con.execute("UPDATE observer_candidates SET expiry_ms=?", (now - 1000,))
    con.commit()
    con.close()
    pending = SignalResolver(path=db).get_pending_signals()
    assert pending
    assert pending[0]["tps"] == [1.11]
    assert pending[0]["expired"] is True
    assert pending[0]["resolver_state"] == "EXPIRED_PENDING_COUNTERFACTUAL"


def test_dedupe_merges_same_setup_across_motors_without_losing_markers():
    rows = [
        {"symbol": "EURUSD", "direction": "SELL", "entry": 1.1000,
         "pip_size": 0.0001, "engine": "CORE-SCALP", "created_ms": 2000, "score": 3.7},
        {"symbol": "EURUSD", "direction": "SELL", "entry": 1.10015,
         "pip_size": 0.0001, "engine": "Q-MOE", "created_ms": 3000, "score": 3.8},
    ]
    result = dedupe_signals(rows, 15)
    assert len(result) == 1
    assert result[0]["engine"] == "Q-MOE"
    assert set(result[0]["contributing_engines"]) == {"CORE-SCALP", "Q-MOE"}
    assert result[0]["merged_engine_signals"][0]["engine"] == "CORE-SCALP"


def test_pair_engine_check_includes_engine_diagnostics_even_when_waiting():
    result = PairEngineCheck().verify_all_pairs({"symbols": {
        "USDJPY": {
            "signals": [],
            "engine_diagnostics": {"SCALP": {"status": "BLOCKED", "reasons": ["M5_DATA_MISSING"]}},
            "usd_jpy_engines": {"state": "PARTIAL", "motors": {
                "USDJPY-TREND": {"available": False, "reason": "H1_HISTORY_INSUFFICIENT"}
            }},
        }
    }})
    assert result["USDJPY"]["state"] == "READY"
    assert result["USDJPY"]["engine_diagnostics"]["SCALP"]["status"] == "BLOCKED"
    assert result["USDJPY"]["engine_diagnostics"]["USDJPY-TREND"]["status"] == "NO_DATA"


def test_resolver_expires_stale_counterfactual_candidate_after_48_hours(tmp_path):
    from app.quant_lab.observer import record_candidates, update_counterfactuals, observer_report
    from app.quant_lab.quality_governance import SignalResolver

    db = str(tmp_path / "observer.sqlite3")
    created = int(time.time() * 1000) - 49 * 60 * 60 * 1000
    analysis = {"meta_governance": {"decisions": [{
        "symbol": "EURUSD", "direction": "BUY", "entry": 1.1000,
        "stop_loss": 1.0980, "take_profits": [1.1020, 1.1040, 1.1060],
        "decision": "ACCEPTED", "motor_id": "CORE-SCALP",
        "cycle": "SCALP", "created_ms": created, "expires_minutes": 10080,
        "reason_codes": [],
    }]}}
    assert record_candidates(analysis, "stale-candidate", db)["recorded"] == 1
    result = SignalResolver(max_age_hours=48, path=db).resolve_batch(
        {"now_ms": int(time.time() * 1000), "quotes": {}, "bars": {}}
    )
    assert result["resolved"] == 1
    report = observer_report(db)
    assert report["resolved_count"] == 1
    assert any(x["outcome"] == "EXPIRED" for x in report["outcomes_by_decision"])


def test_context_conflicts_are_not_classified_as_hard_vetoes(tmp_path):
    db = str(tmp_path / "context-vetoes.sqlite3")
    rows = [(i, "REVIEW", ["HIDDEN_SELF_HEDGE_WITHIN_SPREAD"], "BUY", "CORE") for i in range(20)]
    rows += [(i + 20, "REVIEW", ["HIGH_MODEL_UNCERTAINTY"], "SELL", "CORE") for i in range(20)]
    rows += [(i + 40, "ACCEPTED", [], "BUY", "CORE") for i in range(10)]
    rows += [(i + 50, "REJECTED", ["INVALID_PRICE_DATA"], "BUY", "CORE") for i in range(2)]
    _observer_db(db, rows)
    health = VetoBalancer(path=db, max_reject_pct=0.2).check_veto_health()
    assert health["HIDDEN_SELF_HEDGE_WITHIN_SPREAD"]["status"] == "DISABLED"
    assert health["HIGH_MODEL_UNCERTAINTY"]["status"] == "DISABLED"
    assert health["INVALID_PRICE_DATA"]["status"] == "HARD_VETO"
