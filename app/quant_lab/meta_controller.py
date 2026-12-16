"""ELIA QUANT meta-controller with enforced uncertainty and risk governance."""
from __future__ import annotations
import math
import os
import time
from datetime import datetime, timezone
from typing import Any
from .quality_governance import VetoBalancer, PromotionRule
HARD_VETOES = {"INVALID_DIRECTION", "INVALID_ENTRY", "INVALID_STOP", "INVALID_TARGETS", "HIDDEN_SELF_HEDGE_WITHIN_SPREAD", "INVALID_PRICE_DATA", "HIGH_MODEL_UNCERTAINTY", "USDJPY_CALCULATION_QUARANTINE"}
COUNTERFACTUAL_ONLY_VETOES = {"REGIME_ENGINE_MISMATCH"}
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
    if uncertainty is not None and uncertainty > 0.60: hard.append("HIGH_MODEL_UNCERTAINTY")
    return hard, soft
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
def _origin_candle_reference(snapshot: dict[str, Any], symbol: str, cycle: str,
                             now_ms: int) -> tuple[int | None, str | None]:
    """Return the last fully closed source candle for a candidate's own horizon."""
    frames = {
        "SCALP": ("M5", 300_000),
        "SWING": ("H4", 14_400_000),
        "MULTI_DAY": ("H4", 14_400_000),
        "REVERSAL": ("M15", 900_000),
    }
    timeframe, frame_ms = frames.get(str(cycle).upper(), ("M5", 300_000))
    rows = (((snapshot.get("bars") or {}).get(symbol) or {}).get(timeframe) or [])
    if not isinstance(rows, list):
        return None, timeframe
    for row in reversed(rows):
        if not isinstance(row, dict) or row.get("complete") is False:
            continue
        value = row.get("ts") or row.get("timestamp") or row.get("time")
        try:
            if isinstance(value, str) and not value.strip().isdigit():
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    continue
                timestamp_ms = int(parsed.timestamp() * 1000)
            else:
                timestamp_ms = int(float(value))
                if timestamp_ms < 10_000_000_000:
                    timestamp_ms *= 1000
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        if timestamp_ms + frame_ms <= now_ms:
            return timestamp_ms, timeframe
    return None, timeframe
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
    promotion_rule = PromotionRule(
        score_threshold=float(os.environ.get('ELIA_QUANT_ACTIVE_SCORE_THRESHOLD', '3.50')),
        uncertainty_max=float(os.environ.get('ELIA_QUANT_ACTIVE_UNCERTAINTY_MAX', '0.50')),
        require_corroboration=True,
    )
    thesis_groups: dict[str, list[dict[str, Any]]] = {}
    thesis_signal_refs: dict[str, list[dict[str, Any]]] = {}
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
                            reasons.append("ANTI_CHASING_ENTRY")
                            state = "WATCHLIST"
                        break
            prepared.append({"symbol": symbol, "index": index, "signal": signal, "reasons": reasons, "decision": state})
        for i, left in enumerate(prepared):
            if left["decision"] == "REJECTED": continue
            a, ea = left["signal"], _number(left["signal"].get("entry"))
            for right in prepared[i+1:]:
                b, eb = right["signal"], _number(right["signal"].get("entry"))
                if tolerance > 0 and right["decision"] != "REJECTED" and a.get("direction") != b.get("direction") and ea is not None and eb is not None and abs(ea-eb) <= tolerance + 1e-12:
                    left["reasons"].append("HIDDEN_SELF_HEDGE_WITHIN_SPREAD")
                    right["reasons"].append("HIDDEN_SELF_HEDGE_WITHIN_SPREAD")
                    left["decision"] = right["decision"] = "REJECTED"
        active = []
        for candidate in prepared:
            signal, state = candidate["signal"], candidate["decision"]
            reasons = list(dict.fromkeys(candidate["reasons"]))
            beta = _number(signal.get("beta"))
            if beta is None: beta = _number((signal.get("governance") or {}).get("beta"))
            beta_multiplier = 0.5 if beta is not None and abs(beta) >= 0.95 else 1.0
            if beta_multiplier < 1: reasons.append("REGIME_EXTREME")
            soft_vetoes = list(dict.fromkeys(signal.get("soft_vetoes") or []))
            if soft_vetoes: beta_multiplier = min(beta_multiplier, 0.5)
            # Preserve regime-router and volatility reductions attached upstream.
            existing_risk = signal.get("risk_governance") if isinstance(signal.get("risk_governance"), dict) else {}
            upstream_multiplier = _number(existing_risk.get("risk_budget_multiplier"))
            if upstream_multiplier is None:
                upstream_multiplier = 1.0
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
                            "SELECT COUNT(*) FROM observer_candidates WHERE engine LIKE ? AND outcome IN ('TP1','TP2','TP3')",
                            (f"%{engine_name}%",)
                        ).fetchone()[0]
                        _resolved_n = _oc.execute(
                            "SELECT COUNT(*) FROM observer_candidates WHERE engine LIKE ? AND outcome IN ('TP1','TP2','TP3','SL')",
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
            # CORE-SCALP is quarantined in WATCHLIST while its adverse OBSERVER results are investigated.
            is_core_scalp_quarantined = engine_name == "CORE-SCALP"
            if is_core_scalp_quarantined and state != "REJECTED":
                state = "WATCHLIST"
                reasons.append("CORE_SCALP_QUARANTINE")
            # Evaluate both clean candidates and WATCHLIST candidates. Soft vetoes
            # remain visible and reduce the research risk budget; they do not prevent
            # promotion once the explicit quality checks pass.
            news_only_review = (
                state == "REVIEW" and not incomplete
                and set(effective_warnings).issubset({"UNRESOLVED_HIGH_IMPACT_RELEASE"})
            )
            if state in ("ACCEPTED", "WATCHLIST") or news_only_review:
                try:
                    utc_now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
                    fx_week_open = utc_now.weekday() < 5 and not (utc_now.weekday() == 4 and utc_now.hour >= 22)
                    fx_week_open = fx_week_open or (utc_now.weekday() == 6 and utc_now.hour >= 22)
                    same_side_engines = signal.get("contributing_engines") or []
                    if not same_side_engines:
                        same_side_engines = [str(x.get("motor_id")) for x in (signal.get("motor_observers") or [])
                                             if isinstance(x, dict) and str(x.get("status") or "").upper()
                                             in ("SIGNAL", "ACTIVE", "BUY", "SELL")]
                    # A quarantined motor remains visible for audit but cannot count as
                    # independent corroboration for another motor's promotion.
                    same_side_engines = [
                        x for x in same_side_engines
                        if (str(x.get("motor_id") or x.get("engine") or "") if isinstance(x, dict)
                            else str(x)).upper() != "CORE-SCALP"
                    ]
                    # PromotionRule reads this field directly; persist the filtered
                    # corroboration set so quarantined motors cannot be counted again.
                    signal["contributing_engines"] = list(same_side_engines)
                    promotion = promotion_rule.evaluate(signal, {
                        "session_ok": bool(signal.get("session_ok", fx_week_open)),
                        "gates_blocked": any(reason in reasons for reason in (
                            "REVERSAL_PENDING_50_RESOLVED_SAMPLES",
                            "VOLATILITY_DEAD_SCALP_REVIEW",
                            "VOLATILITY_EXTREME_MANUAL_REVIEW",
                        )),
                    })
                    # Use only independently emitted technical engines; research
                    # forecasts, DXY and news context are not corroborating votes.
                    promotion["confirmed_engines"] = list(dict.fromkeys(str(x) for x in same_side_engines if x))
                    signal["promotion"] = promotion
                    if promotion.get("status") == "ACTIVE" and not is_core_scalp_quarantined:
                        state = "ACTIVE"
                    if is_core_scalp_quarantined:
                        promotion["status"] = "QUARANTINED"
                        promotion["failed"] = ["CORE_SCALP_QUARANTINE"]
                    # Keep an otherwise clean candidate visible as ACCEPTED when
                    # promotion evidence is incomplete; never relabel it ACTIVE.
                except Exception:
                    signal["promotion"] = {"status": "WATCHLIST", "failed": ["PROMOTION_CHECK_UNAVAILABLE"]}
                    # Preserve the underlying accepted/watchlist state on diagnostic failure.
            thesis = _thesis_key(symbol, str(signal.get("direction") or "").upper())
            signal["thesis"] = {"id": thesis, "risk_budget_unit": "ONE_RISK_PER_THESIS"}
            motor = str(signal.get("motor_id") or signal.get("source") or signal.get("engine") or signal.get("cycle") or "CORE")
            cycle_name = str(signal.get("cycle") or signal.get("engine") or "SCALP").upper()
            origin_ts, origin_tf = _origin_candle_reference(snapshot, symbol, cycle_name, now_ms)
            record = {"symbol": symbol, "candidate_index": candidate["index"], "motor_id": motor, "engine": signal.get("engine"), "cycle": cycle_name, "direction": signal.get("direction"), "entry": signal.get("entry"), "stop_loss": signal.get("stop_loss"), "take_profits": signal.get("take_profits") or [], "decision": state, "vetoed": state == "REJECTED", "reason_codes": reasons, "thesis_id": thesis, "risk_budget_multiplier": multiplier, "created_ms": generated_at_ms, "expires_minutes": signal.get("expires_minutes"), "origin_candle_ts_ms": origin_ts, "origin_timeframe": origin_tf, "setup_id": signal.get("setup_id") or signal.get("signal_id"), "uncertainty": signal.get("uncertainty"), "regime": signal.get("regime"), "beta": beta, "score": signal.get("score"), "engines_available": signal.get("engines_available") or signal.get("motor_observers") or {}}
            try:
                from .observer import feedback_for_engine
                record["observer_feedback"] = feedback_for_engine(motor, signal.get("score"))
            except Exception:
                record["observer_feedback"] = {"calibration_state": "UNAVAILABLE",
                    "policy": "ANNOTATION_ONLY_NO_AUTOMATIC_VETO_TUNING", "execution_enabled": False}
            decisions.append(record)
            if state != "REJECTED":
                thesis_groups.setdefault(thesis, []).append(record)
                thesis_signal_refs.setdefault(thesis, []).append(signal)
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
    theses = []
    for key, rows in sorted(thesis_groups.items()):
        thesis_symbols = sorted({r["symbol"] for r in rows})
        # EURUSD/GBPUSD outputs sharing one USD thesis share a single risk unit.
        share = 1.0 / max(1, len(thesis_symbols))
        for record in rows:
            current_record_budget = _number(record.get("risk_budget_multiplier"))
            if current_record_budget is None:
                current_record_budget = 1.0
            record["risk_budget_multiplier"] = round(min(current_record_budget, share), 4)
        for signal in thesis_signal_refs.get(key, []):
            thesis_meta = signal.setdefault("thesis", {})
            thesis_meta["risk_budget_units"] = 1
            thesis_meta["risk_budget_share"] = round(share, 4)
            risk = signal.get("risk_governance") if isinstance(signal.get("risk_governance"), dict) else {}
            current_signal_budget = _number(risk.get("risk_budget_multiplier"))
            if current_signal_budget is None:
                current_signal_budget = 1.0
            risk["risk_budget_multiplier"] = round(min(current_signal_budget, share), 4)
            risk["thesis_risk_share"] = round(share, 4)
            risk["execution_enabled"] = False
            signal["risk_governance"] = risk
        theses.append({
            "thesis_id": key, "rendered_signals": len(rows),
            "independent_thesis_count": 1, "risk_budget_units": 1,
            "symbols": thesis_symbols, "risk_budget_share_per_symbol": round(share, 4),
            "risk_budget_multiplier": min(r["risk_budget_multiplier"] for r in rows),
        })
    return {"version": "elia-meta-controller-v2", "mode": "GOVERNED_RESEARCH_NO_EXECUTION", "summary": {**summary, "rendered_signal_count": summary["received"], "independent_thesis_count": len(thesis_groups)}, "decisions": decisions, "theses": theses, "hard_veto_codes": sorted(HARD_VETOES), "watchlist_codes": ["ANTI_CHASING_ENTRY"], "execution_enabled": False}
