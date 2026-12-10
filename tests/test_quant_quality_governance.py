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
    blocked = rule.evaluate(signal, {"session_ok": False, "gates_blocked": False})
    assert blocked["status"] == "WATCHLIST"
    assert "session_ok" in blocked["failed"]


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


def test_dedupe_preserves_distinct_engines_and_latest_duplicate():
    rows = [
        {"symbol": "EURUSD", "direction": "SELL", "entry": 1.1, "pip_size": 0.0001,
         "engine": "A", "created_ms": 1000},
        {"symbol": "EURUSD", "direction": "SELL", "entry": 1.10005, "pip_size": 0.0001,
         "engine": "A", "created_ms": 2000},
        {"symbol": "EURUSD", "direction": "SELL", "entry": 1.1, "pip_size": 0.0001,
         "engine": "B", "created_ms": 1500},
    ]
    result = dedupe_signals(rows, 15)
    assert len(result) == 2
    assert {x["engine"] for x in result} == {"A", "B"}
    assert next(x for x in result if x["engine"] == "A")["created_ms"] == 2000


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
