"""ELIA QUANT meta-controller with enforced uncertainty and risk governance."""
from __future__ import annotations
import math
import os
import time
from datetime import datetime, timezone
from typing import Any
from .quality_governance import VetoBalancer, PromotionRule
HARD_VETOES = {"INVALID_DIRECTION", "INVALID_ENTRY", "INVALID_STOP", "INVALID_TARGETS", "INVALID_PRICE_DATA", "USDJPY_CALCULATION_QUARANTINE"}
COUNTERFACTUAL_ONLY_VETOES = {"REGIME_ENGINE_MISMATCH"}
ADVISORY_WARNINGS = {"LOW_LIQUIDITY_SESSION", "STRONG_MTF_OPPOSITION", "UNRESOLVED_HIGH_IMPACT_RELEASE", "HIGH_IMPACT_NEWS_UPCOMING_REVIEW", "SPREAD_CONSUMES_RISK_BUDGET", "VOLATILITY_DEAD_SCALP_REVIEW", "HIDDEN_SELF_HEDGE_WITHIN_SPREAD_REVIEW", "D1_STRONGLY_OPPOSED", "DXY_CONTEXT_CONFLICT"}
def _number(value: Any) -> float | None:
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None
def _validate_candidate(signal: dict[str, Any]) -> tuple[list[str], list[str]]:
    hard, soft = [], []
    direction = str(signal.get("direction") or "").upper()
    if direction not in ("BUY", "SELL"): return ["INVALID_DIRECTION"], []
    entry, stop = _number(signal.get("entry")), _number(signal.get("stop_loss"))
    targets = signal.get("take_profits")
    if entry is None or entry <= 0: hard.append("INVALID_ENTRY")
    if stop is None: soft.append("MISSING_STOP")
    elif stop <= 0 or entry is None or (direction == "BUY" and stop >= entry) or (direction == "SELL" and stop <= entry): hard.append("INVALID_STOP")
    if targets is None or targets == []: soft.append("MISSING_TARGETS")
    elif not isinstance(targets, list): hard.append("INVALID_TARGETS")
    else:
        parsed = [_number(x) for x in targets]
        if any(x is None for x in parsed): hard.append("INVALID_TARGETS")
        elif entry is not None and direction == "BUY" and (any(x <= entry for x in parsed) or parsed != sorted(parsed)): hard.append("INVALID_TARGETS")
        elif entry is not None and direction == "SELL" and (any(x >= entry for x in parsed) or parsed != sorted(parsed, reverse=True)): hard.append("INVALID_TARGETS")
    uncertainty = _number(signal.get("uncertainty"))
    cycle = str(signal.get("cycle") or signal.get("engine") or "SCALP").upper()
    if "MULTI" in cycle or "POSITION" in cycle:
        uncertainty_limit = _env_float("ELIA_QUANT_MULTI_DAY_ACTIVE_UNCERTAINTY_MAX", 0.75, 0.0, 1.0)
    elif "SWING" in cycle:
        uncertainty_limit = _env_float("ELIA_QUANT_SWING_ACTIVE_UNCERTAINTY_MAX", 0.75, 0.0, 1.0)
    else:
        uncertainty_limit = _env_float("ELIA_QUANT_ACTIVE_UNCERTAINTY_MAX", 0.60, 0.0, 1.0)
    if uncertainty is not None and uncertainty > uncertainty_limit:
        soft.append("HIGH_MODEL_UNCERTAINTY_REVIEW")
    return hard, soft

def _env_float(name: str, default: float, lower: float, upper: float) -> float:
    try:
        value = float(os.environ.get(name, str(default)))
        if not math.isfinite(value):
            return default
        return max(lower, min(upper, value))
    except (TypeError, ValueError, OverflowError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    value = str(raw).strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    return default


def _promotion_rule_for_signal(signal: dict[str, Any]) -> PromotionRule:
    """Keep Scalp promotion unchanged; tune Swing/Multi-Day independently."""
    cycle = str(signal.get("cycle") or signal.get("engine") or "SCALP").upper()
    if "MULTI" in cycle or "POSITION" in cycle:
        horizon = "MULTI_DAY"
    elif "SWING" in cycle:
        horizon = "SWING"
    else:
        return PromotionRule(
            score_threshold=_env_float("ELIA_QUANT_ACTIVE_SCORE_THRESHOLD", 3.50, 0.0, 100.0),
            uncertainty_max=_env_float("ELIA_QUANT_ACTIVE_UNCERTAINTY_MAX", 0.50, 0.0, 1.0),
            require_corroboration=_env_bool("ELIA_QUANT_ACTIVE_REQUIRE_CORROBORATION", True),
        )
    return PromotionRule(
        score_threshold=_env_float(f"ELIA_QUANT_{horizon}_ACTIVE_SCORE_THRESHOLD", 2.30, 0.0, 100.0),
        uncertainty_max=_env_float(f"ELIA_QUANT_{horizon}_ACTIVE_UNCERTAINTY_MAX", 0.75, 0.0, 1.0),
        require_corroboration=_env_bool(f"ELIA_QUANT_{horizon}_REQUIRE_CORROBORATION", False),
    )


def _active_entries() -> dict[str, list[dict[str, Any]]]:
    try:
        from .auto_signal_history import _connect
        con = _connect()
        try:
            rows = con.execute("SELECT symbol,direction,entry,cycle,engine,created_ms FROM signals WHERE status IN ('OPEN','TP1','TP2') ORDER BY created_ms DESC").fetchall()
            out: dict[str, list[dict[str, Any]]] = {}
            for row in rows: out.setdefault(str(row["symbol"]), []).append(dict(row))
            return out
        finally: con.close()
    except Exception: return {}
def _thesis_key(symbol: str, direction: str) -> str:
    if symbol in ("EURUSD", "GBPUSD"): return "USD_STRENGTH" if direction == "SELL" else "USD_WEAKNESS"
    return f"{symbol}_{direction}"
def apply_meta_controller(symbols: dict[str, Any], snapshot: dict[str, Any], generated_at_ms: int | None = None, prior_signals: dict[str, list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    decisions = []
    summary = {"received": 0, "accepted": 0, "review": 0, "watchlist": 0, "vetoed": 0}
    history = prior_signals if prior_signals is not None else _active_entries()
    now_ms = int(generated_at_ms or time.time() * 1000)
    veto_balancer = VetoBalancer(max_reject_pct=float(os.environ.get('ELIA_QUANT_VETO_REJECT_CAP', '0.40')))
    try:
        veto_health = veto_balancer.check_veto_health(datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc))
    except Exception:
        veto_health = {}
    thesis_groups: dict[str, list[dict[str, Any]]] = {}
    for symbol, item in symbols.items():
        if not isinstance(item, dict): continue
        prepared = []
        quote = ((snapshot.get("quotes") or {}).get(symbol) or {})
        bid, ask = _number(quote.get("bid")), _number(quote.get("ask"))
        spread = max(0.0, ask-bid) if bid is not None and ask is not None and ask >= bid else 0.0
        pip = 0.01 if symbol.endswith("JPY") else 0.0001
        # Hidden self-hedge requires a verified live spread; do not invent a pip tolerance when quotes are missing.
        tolerance = spread if bid is not None and ask is not None and ask > bid else 0.0
        for index, signal in enumerate(item.get("signals") or []):
            if not isinstance(signal, dict): continue
            summary["received"] += 1
            hard, incomplete = _validate_candidate(signal)
            warnings = list((signal.get("governance") or {}).get("warnings") or [])
            effective_warnings = []
            soft_vetoes = list(signal.get("soft_vetoes") or [])
            reasons = list(hard) + list(incomplete)
            if "HIGH_MODEL_UNCERTAINTY_REVIEW" in incomplete:
                veto_balancer.apply_soft_mode("HIGH_MODEL_UNCERTAINTY", signal, multiplier=0.5)
                soft_vetoes.append("HIGH_MODEL_UNCERTAINTY")
            for warning in warnings:
                if str(warning) in HARD_VETOES:
                    if str(warning) not in hard:
                        hard.append(str(warning))
                    reasons.append(str(warning))
                    continue
                if str(warning) in COUNTERFACTUAL_ONLY_VETOES:
                    diagnostic = signal.setdefault("counterfactual_only_vetoes", [])
                    if str(warning) not in diagnostic:
                        diagnostic.append(str(warning))
                    reasons.append(str(warning) + "_COUNTERFACTUAL_ONLY")
                    continue
                if str(warning) in ADVISORY_WARNINGS:
                    advisory_health = veto_health.get(str(warning), {})
                    advisory_status = str(advisory_health.get("status") or "OK").upper()
                    veto_balancer.apply_soft_mode(
                        str(warning), signal, multiplier=0.5,
                        disabled=(advisory_status == "DISABLED")
                    )
                    if str(warning) not in soft_vetoes:
                        soft_vetoes.append(str(warning))
                    reasons.append(str(warning) + ("_DISABLED" if advisory_status == "DISABLED"
                                                   else "_SOFT_MODE" if advisory_status == "SOFT_MODE"
                                                   else ""))
                    if advisory_status not in ("DISABLED", "SOFT_MODE"):
                        effective_warnings.append(str(warning))
                    continue
                health = veto_health.get(str(warning), {})
                veto_status = str(health.get("status") or "OK").upper()
                # Non-integrity vetoes above the 40% cap become annotations,
                # not candidate rejection/watchlist gates. Hard vetoes never soften.
                if str(warning) not in HARD_VETOES and veto_status in ("SOFT_MODE", "DISABLED"):
                    veto_balancer.apply_soft_mode(
                        str(warning), signal, multiplier=0.5,
                        disabled=(veto_status == "DISABLED")
                    )
                    if str(warning) not in soft_vetoes:
                        soft_vetoes.append(str(warning))
                    reasons.append(str(warning) + "_" + veto_status)
                else:
                    effective_warnings.append(str(warning))
                    reasons.append(str(warning))
            signal["soft_vetoes"] = list(dict.fromkeys(soft_vetoes))
            state = "REJECTED" if hard else "REVIEW" if incomplete or effective_warnings else "ACCEPTED"
            if not hard and any(reason in effective_warnings for reason in (
                "VOLATILITY_DEAD_SCALP_REVIEW", "VOLATILITY_EXTREME_MANUAL_REVIEW",
            )):
                state = "WATCHLIST"
            entry = _number(signal.get("entry"))
            if not hard and entry is not None:
                for previous in (history.get(symbol) or []):
                    if str(previous.get("direction", "")).upper() != str(signal.get("direction", "")).upper(): continue
                    old = _number(previous.get("entry"))
                    if old is None: continue
                    previous_ms = _number(previous.get("created_ms"))
                    # Anti-chasing compares only with a same-direction setup from the last 60 minutes.
                    if previous_ms is None or now_ms - int(previous_ms) > 60 * 60 * 1000 or now_ms < int(previous_ms):
                        continue
                    move = (entry-old)/pip
                    worse = (signal.get("direction") == "SELL" and move < -15) or (signal.get("direction") == "BUY" and move > 15)
                    if worse:
                        anti_health = veto_health.get("ANTI_CHASING_ENTRY", {})
                        signal["anti_chasing"] = {"previous_entry": old, "new_entry": entry,
                            "adverse_entry_move_pips": round(abs(move), 1), "lookback_minutes": 60,
                            "veto_health": anti_health.get("status", "OK")}
                        if anti_health.get("status") in ("SOFT_MODE", "DISABLED"):
                            disabled = anti_health.get("status") == "DISABLED"
                            veto_balancer.apply_soft_mode(
                                "ANTI_CHASING_ENTRY", signal, multiplier=0.5, disabled=disabled
                            )
                            reasons.append("ANTI_CHASING_ENTRY_" + anti_health.get("status"))
                            signal.setdefault("soft_vetoes", []).append("ANTI_CHASING_ENTRY")
                        else:
                            # Late entry is an advisory risk condition, not a reason
                            # to hide a potentially valid continuation candidate.
                            veto_balancer.apply_soft_mode("ANTI_CHASING_ENTRY", signal, multiplier=0.5)
                            reasons.append("ANTI_CHASING_ENTRY_REVIEW")
                            signal.setdefault("soft_vetoes", []).append("ANTI_CHASING_ENTRY")
                        break
            prepared.append({"symbol": symbol, "index": index, "signal": signal, "reasons": reasons,
                             "decision": state, "incomplete": list(incomplete),
                             "effective_warnings": list(effective_warnings)})
        for i, left in enumerate(prepared):
            if left["decision"] == "REJECTED": continue
            a, ea = left["signal"], _number(left["signal"].get("entry"))
            for right in prepared[i+1:]:
                b, eb = right["signal"], _number(right["signal"].get("entry"))
                if tolerance > 0 and right["decision"] != "REJECTED" and a.get("direction") != b.get("direction") and ea is not None and eb is not None and abs(ea-eb) <= tolerance + 1e-12:
                    # Opposing candidates at effectively the same executable price
                    # are a conflict to review, not proof that both theses are invalid.
                    # Keep both visible to the Observer; neither can be promoted from REVIEW.
                    hedge_warning = "HIDDEN_SELF_HEDGE_WITHIN_SPREAD_REVIEW"
                    left["reasons"].append(hedge_warning)
                    right["reasons"].append(hedge_warning)
                    left["effective_warnings"].append(hedge_warning)
                    right["effective_warnings"].append(hedge_warning)
                    veto_balancer.apply_soft_mode(hedge_warning, a, multiplier=0.5)
                    veto_balancer.apply_soft_mode(hedge_warning, b, multiplier=0.5)
                    for candidate_signal in (a, b):
                        markers=candidate_signal.setdefault("soft_vetoes", [])
                        if hedge_warning not in markers:
                            markers.append(hedge_warning)
                    left["decision"] = right["decision"] = "REVIEW"
        active = []
        for candidate in prepared:
            signal, state = candidate["signal"], candidate["decision"]
            incomplete = list(candidate.get("incomplete") or [])
            effective_warnings = list(candidate.get("effective_warnings") or [])
            reasons = list(dict.fromkeys(candidate["reasons"]))
            beta = _number(signal.get("beta"))
            if beta is None: beta = _number((signal.get("governance") or {}).get("beta"))
            beta_multiplier = 0.5 if beta is not None and abs(beta) >= 0.95 else 1.0
            if beta_multiplier < 1: reasons.append("REGIME_EXTREME")
            soft_vetoes = list(dict.fromkeys(signal.get("soft_vetoes") or []))
            if soft_vetoes: beta_multiplier = min(beta_multiplier, 0.5)
            # Preserve regime-router and volatility reductions attached upstream.
            existing_risk = signal.get("risk_governance") if isinstance(signal.get("risk_governance"), dict) else {}
            upstream_multiplier = _number(existing_risk.get("risk_budget_multiplier")) or 1.0
            multiplier = min(upstream_multiplier, beta_multiplier)
            signal["risk_governance"] = {**existing_risk,
                "regime_extreme": beta_multiplier < 1, "risk_budget_multiplier": multiplier,
                "beta": beta, "soft_vetoes": soft_vetoes, "execution_enabled": False}
            # Require 50 resolved outcomes (TP or SL), not 50 wins, before reversal promotion.
            engine_name = str(signal.get("motor_id") or signal.get("engine") or signal.get("source") or "").upper()
            if "REVERSAL" in engine_name:
                try:
                    from .observer import _connect as _observer_connect
                    _oc = _observer_connect()
                    try:
                        _tp_n = _oc.execute(
                            """SELECT COUNT(*) FROM observer_candidates WHERE engine LIKE ?
                               AND outcome IN ('TP1','TP2','TP3')
                               AND json_extract(raw_json,'$.counterfactual_quality')='EXECUTABLE_BID_ASK'""",
                            (f"%{engine_name}%",)
                        ).fetchone()[0]
                        _resolved_n = _oc.execute(
                            """SELECT COUNT(*) FROM observer_candidates WHERE engine LIKE ?
                               AND outcome IN ('TP1','TP2','TP3','SL')
                               AND json_extract(raw_json,'$.counterfactual_quality')='EXECUTABLE_BID_ASK'""",
                            (f"%{engine_name}%",)
                        ).fetchone()[0]
                    finally:
                        _oc.close()
                except Exception:
                    _tp_n, _resolved_n = 0, 0
                signal["reversal_engine_status"] = {
                    "state": "DISABLED_PENDING_SAMPLES" if _resolved_n < 50 else "SHADOW_EVALUATION_READY",
                    "resolved_samples": int(_resolved_n), "resolved_tp_samples": int(_tp_n),
                    "required_resolved_samples": 50,
                }
                if _resolved_n < 50:
                    state = "WATCHLIST"
                    reasons.append("REVERSAL_PENDING_50_RESOLVED_SAMPLES")
            # CORE-SCALP is not blanket-quarantined. It follows the same evidence
            # gates as every technical engine; Observer continues tracking its outcomes.
            # Evaluate both clean candidates and WATCHLIST candidates. Soft vetoes
            # remain visible and reduce the research risk budget; they do not prevent
            # promotion once the explicit quality checks pass.
            advisory_only_review = (
                state == "REVIEW" and not incomplete and bool(effective_warnings)
                and set(effective_warnings).issubset(ADVISORY_WARNINGS)
            )
            if state in ("ACCEPTED", "WATCHLIST") or advisory_only_review:
                try:
                    utc_now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
                    fx_week_open = utc_now.weekday() < 5 and not (utc_now.weekday() == 4 and utc_now.hour >= 22)
                    fx_week_open = fx_week_open or (utc_now.weekday() == 6 and utc_now.hour >= 22)
                    same_side_engines = signal.get("contributing_engines") or []
                    if not same_side_engines:
                        same_side_engines = [str(x.get("motor_id")) for x in (signal.get("motor_observers") or [])
                                             if isinstance(x, dict) and str(x.get("status") or "").upper()
                                             in ("SIGNAL", "ACTIVE", "BUY", "SELL")]
                    # Every independently emitting technical engine counts equally;
                    # research forecasts, DXY and news context remain non-voting.
                    # PromotionRule reads this field directly; persist the validated
                    # technical corroboration set for transparent audit.
                    signal["contributing_engines"] = list(same_side_engines)
                    promotion = _promotion_rule_for_signal(signal).evaluate(signal, {
                        "session_ok": bool(signal.get("session_ok", fx_week_open)),
                        "gates_blocked": any(reason in reasons for reason in (
                            "REVERSAL_PENDING_50_RESOLVED_SAMPLES",
                            "VOLATILITY_EXTREME_MANUAL_REVIEW",
                        )),
                    })
                    # Use only independently emitted technical engines; research
                    # forecasts, DXY and news context are not corroborating votes.
                    promotion["confirmed_engines"] = list(dict.fromkeys(str(x) for x in same_side_engines if x))
                    signal["promotion"] = promotion
                    if promotion.get("status") == "ACTIVE":
                        state = "ACTIVE"
                    # Keep an otherwise clean candidate visible as ACCEPTED when
                    # promotion evidence is incomplete; never relabel it ACTIVE.
                except Exception:
                    signal["promotion"] = {"status": "WATCHLIST", "failed": ["PROMOTION_CHECK_UNAVAILABLE"]}
                    # Preserve the underlying accepted/watchlist state on diagnostic failure.
            thesis = _thesis_key(symbol, str(signal.get("direction") or "").upper())
            signal["thesis"] = {"id": thesis, "risk_budget_unit": "ONE_RISK_PER_THESIS"}
            motor = str(signal.get("motor_id") or signal.get("source") or signal.get("engine") or signal.get("cycle") or "CORE")
            record = {"symbol": symbol, "candidate_index": candidate["index"], "motor_id": motor, "engine": signal.get("engine"), "cycle": signal.get("cycle") or signal.get("engine"), "direction": signal.get("direction"), "entry": signal.get("entry"), "stop_loss": signal.get("stop_loss"), "take_profits": signal.get("take_profits") or [], "decision": state, "vetoed": state == "REJECTED", "reason_codes": reasons, "thesis_id": thesis, "risk_budget_multiplier": multiplier, "created_ms": generated_at_ms, "expires_minutes": signal.get("expires_minutes"), "uncertainty": signal.get("uncertainty"), "regime": signal.get("regime"), "beta": beta, "score": signal.get("score"), "engines_available": signal.get("engines_available") or signal.get("motor_observers") or {}}
            try:
                from .observer import feedback_for_engine
                record["observer_feedback"] = feedback_for_engine(motor, signal.get("score"))
            except Exception:
                record["observer_feedback"] = {"calibration_state": "UNAVAILABLE",
                    "policy": "ANNOTATION_ONLY_NO_AUTOMATIC_VETO_TUNING", "execution_enabled": False}
            decisions.append(record)
            if state != "REJECTED": thesis_groups.setdefault(thesis, []).append(record)
            # Explicit per-signal no-execution contract consumed by the read-only Workspace Agent bridge.
            signal["execution_enabled"] = False
            signal["meta_decision"] = {"state": state, "vetoed": state == "REJECTED", "reason_codes": reasons,
                "motor_id": motor, "observer_feedback": record["observer_feedback"], "execution_enabled": False}
            if state == "REJECTED": summary["vetoed"] += 1
            elif state == "WATCHLIST": summary["watchlist"] += 1; active.append(signal)
            elif state == "REVIEW": summary["review"] += 1; active.append(signal)
            else:
                summary["accepted"] += 1
                if state == "ACTIVE": summary.setdefault("active", 0); summary["active"] += 1
                active.append(signal)
        item["signals"] = active
    theses = [{"thesis_id": key, "rendered_signals": len(rows), "independent_thesis_count": 1, "risk_budget_units": 1, "symbols": sorted({r["symbol"] for r in rows}), "risk_budget_multiplier": min(r["risk_budget_multiplier"] for r in rows)} for key, rows in sorted(thesis_groups.items())]
    return {"version": "elia-meta-controller-v2", "mode": "GOVERNED_RESEARCH_NO_EXECUTION", "summary": {**summary, "rendered_signal_count": summary["received"], "independent_thesis_count": len(thesis_groups)}, "decisions": decisions, "theses": theses, "hard_veto_codes": sorted(HARD_VETOES), "watchlist_codes": ["ANTI_CHASING_ENTRY"], "execution_enabled": False}
