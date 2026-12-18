"""Eight-core Elia Trade orchestration.

Four technical setup engines, two independent research forecast engines, and
two timestamp-validated macro/event context engines. Forecast/context cores are
never mixed into a simple majority vote or used to manufacture trade signals.
No order execution is possible here.
"""
from __future__ import annotations

from typing import Any

try:
    from quant_lab.nonlinear_diagnostics import analyze_predictability
except ImportError:
    from .quant_lab.nonlinear_diagnostics import analyze_predictability


def _state(value: Any) -> str:
    if not isinstance(value, dict):
        return "WAIT"
    return str(value.get("state") or value.get("status") or "WAIT").upper()


def attach_eight_core(
    symbols: dict[str, dict[str, Any]],
    snapshot: dict[str, Any],
    dxy_context: dict[str, Any],
    news_context: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Run both forecast cores once and attach an auditable eight-core view."""
    try:
        from probabilistic_forecast_v1 import forecast_snapshot
        from elia_predictive_ai_v1 import predictive_ai_snapshot
    except ImportError:  # package-style imports
        from .probabilistic_forecast_v1 import forecast_snapshot
        from .elia_predictive_ai_v1 import predictive_ai_snapshot

    # Research models receive price history only. DXY/news are validated and
    # displayed by separate context cores; they never become forecast votes.
    forecast_input = dict(snapshot) if isinstance(snapshot, dict) else {}
    forecast_input.pop("dxy", None)
    forecast_input.pop("news", None)
    try:
        statistical = forecast_snapshot(forecast_input)
    except Exception as exc:  # fail closed; never break the main API response
        statistical = {"state": "WAIT", "error": type(exc).__name__, "symbols": {}}
    try:
        predictive = predictive_ai_snapshot(forecast_input)
    except Exception as exc:
        predictive = {"state": "SILENCE", "error": type(exc).__name__, "symbols": {}}

    try:
        from quant_lab.ensemble_overlay import build_ensemble, validate_rate_differentials
        from quant_lab.price_attractors import detect_price_attractors
    except ImportError:
        from .quant_lab.ensemble_overlay import build_ensemble, validate_rate_differentials
        from .quant_lab.price_attractors import detect_price_attractors

    now_ms = snapshot.get('now_ms')
    try:
        now_ms = int(now_ms) if now_ms is not None else 0
    except (TypeError, ValueError):
        now_ms = 0
    rates_context = snapshot.get('rate_differentials') or {}
    try:
        from quant_lab.predictive_models import build_cycle_features, model_readiness
    except ImportError:
        from .quant_lab.predictive_models import build_cycle_features, model_readiness
    predictive_architecture = model_readiness()
    for symbol, result in symbols.items():
        stats_symbol = (statistical.get("symbols") or {}).get(symbol) or {
            "state": "WAIT", "calibration": "NOT_CALIBRATED",
            "reason": "موتور پیش‌بینی آماری در دسترس نیست." if statistical.get("error") else "داده کافی نیست.",
        }
        ai_symbol = (predictive.get("symbols") or {}).get(symbol) or {
            "state": "SILENCE" if predictive.get("error") else "WAIT",
            "reason": "موتور پیش‌بینی هوشمند در دسترس نیست." if predictive.get("error") else "داده کافی نیست.",
        }
        news = news_context.get(symbol, {})
        signals = result.get("signals") or []
        diagnostics = result.get("engine_diagnostics") or {}

        technical_cores = []
        for name in ("SCALP", "SWING", "MULTI_DAY", "REVERSAL"):
            status = "SIGNAL" if any(s.get("engine") == name for s in signals) else str(
                (diagnostics.get(name) or {}).get("status", "WAIT")
            ).upper()
            technical_cores.append({
                "id": name.lower(), "name": name, "type": "technical_setup",
                "status": status, "independent_signal": status == "SIGNAL",
                "details": (diagnostics.get(name) or {}).get("reasons", []),
            })

        # Attach genuine same-pair, same-direction technical corroboration to
        # each candidate. Research forecasts and macro context never count as votes.
        directional = {}
        for candidate in signals:
            side = str(candidate.get("direction") or "").upper()
            motor = str(candidate.get("motor_id") or candidate.get("source") or candidate.get("engine") or "").upper()
            if side in {"BUY", "SELL"} and motor:
                directional.setdefault(side, set()).add(motor)
        directional_total = sum(len(items) for items in directional.values())
        for candidate in signals:
            side = str(candidate.get("direction") or "").upper()
            corroborators = sorted(directional.get(side, set()))
            candidate["contributing_engines"] = corroborators
            candidate["motor_observers"] = [
                {"motor_id": core["name"], "status": core["status"],
                 "role": "TECHNICAL_SETUP_ENGINE"}
                for core in technical_cores
            ]
            if candidate.get("uncertainty") is None:
                # A transparent disagreement diagnostic, not a calibrated
                # probability: zero when all emitted technical setups agree.
                largest_side = max((len(items) for items in directional.values()), default=0)
                candidate["uncertainty"] = round(
                    1.0 - (largest_side / directional_total), 4
                ) if directional_total else 1.0
                candidate["uncertainty_basis"] = "TECHNICAL_DIRECTION_DISAGREEMENT_NOT_CALIBRATED"

        statistical_core = {
            "id": "probabilistic_forecast", "name": "Probabilistic Forecast",
            "type": "research_forecast", "status": _state(stats_symbol),
            "calibration": stats_symbol.get("calibration", "NOT_CALIBRATED"),
            "horizons": stats_symbol.get("horizons", {}),
            "warning": "پژوهشی و غیرکالیبره؛ رأی معاملاتی یا احتمال برد نیست.",
        }
        ai_core = {
            "id": "predictive_ai", "name": "Predictive AI",
            "type": "research_forecast", "status": _state(ai_symbol),
            "horizons": ai_symbol.get("horizons", {}),
            "reversal_risk_pct": ai_symbol.get("reversal_risk_pct"),
            "warning": "پژوهشی؛ فقط پس از اعتبارسنجی مستقل قابل استفاده تصمیمی است.",
        }
        dxy_core = {
            "id": "dxy_context", "name": "DXY Context",
            "type": "macro_context", "status": "READY" if dxy_context.get("ready") else "BLOCKED",
            "trend": dxy_context.get("trend", "UNKNOWN"),
            "source": dxy_context.get("source"),
            "reason": dxy_context.get("reason"),
        }
        news_core = {
            "id": "economic_news_context", "name": "Economic News Context",
            "type": "event_context", "status": "READY" if news.get("ready") else "BLOCKED",
            "calendar_status": (news.get("state") or {}).get("status", "unknown"),
            "source": news.get("source"),
            "reason": news.get("reason"),
        }
        cores = technical_cores + [statistical_core, ai_core, dxy_core, news_core]
        ready_core_count = sum(1 for core in cores if str(core.get("status", "")).upper() in {"SIGNAL", "AVAILABLE", "READY", "CLEAR"})

        # Research-only nonlinear layer: it measures whether the recent price
        # path looks structurally noisy. It does not veto or manufacture signals.
        try:
            nonlinear = analyze_predictability(snapshot, symbol, "M15")
        except Exception as exc:
            nonlinear = {"state": "UNKNOWN", "reason": type(exc).__name__,
                         "trade_gate": "NOT_APPLIED"}
        # Cross-model agreement is displayed only when both independent
        # research engines actually emit a directional forecast for 24h.
        def _research_side(payload: dict[str, Any], ai: bool) -> str:
            h = (payload.get("horizons") or {}).get("24h") or {}
            state = str(h.get("state", "")).upper()
            if ai and state != "PREDICTION":
                return "WAIT"
            if not ai and payload.get("state") not in {"FORECAST_AVAILABLE", "FORECAST"}:
                return "WAIT"
            up = float(h.get("probability_up_pct", h.get("model_probability_up_pct", 0)) or 0)
            down = float(h.get("probability_down_pct", h.get("model_probability_down_pct", 0)) or 0)
            if max(up, down) < 55 or abs(up-down) < 10:
                return "WAIT"
            return "BUY" if up > down else "SELL"
        stat_side = _research_side(stats_symbol, False)
        ai_side = _research_side(ai_symbol, True)
        if stat_side != "WAIT" and ai_side != "WAIT":
            model_agreement = "AGREE" if stat_side == ai_side else "DISAGREE"
        elif stat_side != "WAIT" or ai_side != "WAIT":
            model_agreement = "ONE_MODEL_ONLY"
        else:
            model_agreement = "NO_DIRECTIONAL_MODEL"
        active_sides = sorted({str(s.get("direction", "")).upper() for s in signals
                               if str(s.get("direction", "")).upper() in {"BUY", "SELL"}})
        technical_alignment = ("CONFLICT" if len(active_sides) > 1 else
                               "UNANIMOUS" if len(active_sides) == 1 and len(signals) > 1 else
                               "SINGLE_SETUP" if len(active_sides) == 1 else "NO_TECHNICAL_SIGNAL")
        dxy_trend = str(dxy_context.get("trend", "UNKNOWN")).upper()
        expected_pair_side = "SELL" if dxy_trend == "BUY" else "BUY" if dxy_trend == "SELL" else "UNKNOWN"
        dxy_signal_alignment = ("ALIGNED" if expected_pair_side in active_sides else
                                "OPPOSED" if active_sides and expected_pair_side != "UNKNOWN" else
                                "UNKNOWN")

        pair_rates = validate_rate_differentials(rates_context, symbol, now_ms) if now_ms else {
            "state": "UNAVAILABLE", "reason": "زمان مرجع معتبر برای داده نرخ بهره موجود نیست"
        }
        try:
            price_attractors = detect_price_attractors(
                (((snapshot.get("bars") or {}).get(symbol) or {}).get("M15") or [])
            )
        except Exception as exc:
            price_attractors = {"state": "UNKNOWN", "reason": type(exc).__name__}
        ensemble = build_ensemble(stats_symbol, ai_symbol, "24h")
        try:
            from quant_lab.composite_predictive_brain import build_composite_brain
        except ImportError:
            from .quant_lab.composite_predictive_brain import build_composite_brain
        composite_brain = build_composite_brain(
            symbol=symbol,
            signals=signals,
            statistical=stats_symbol,
            ai=ai_symbol,
            context={
                "dxy_trend": dxy_context.get("trend", "UNKNOWN"),
                "news_state": news.get("state") or {},
            },
        )
        cycle_features = {
            cycle: build_cycle_features(snapshot, symbol, cycle)
            for cycle in ("SCALP", "SWING", "MULTI_DAY", "REVERSAL")
        }

        result["eight_core"] = {
            "version": "elia-eight-core-v1.2",
            "core_count": 8,
            "connected_core_count": 8,
            "ready_core_count": ready_core_count,
            "cores": cores,
            "technical_signal_count": sum(1 for c in technical_cores if c["independent_signal"]),
            "research_forecasts_vote": False,
            "macro_and_news_vote": False,
            "execution_enabled": False,
            "policy": "فقط چهار موتور فنی ستاپ می‌سازند؛ دو پیش‌بینی پژوهشی و دو زمینه کلان مستقل و غیررأیی هستند.",
            "quality_overlay": {
                "nonlinear_predictability": nonlinear,
                "research_ensemble_24h": ensemble,
                "rate_differential_context": pair_rates,
                "repeated_price_zones": price_attractors,
                "three_cycle_model_features": cycle_features,
                "predictive_model_architecture": predictive_architecture,
                "research_model_24h_agreement": model_agreement,
                "research_model_sides": {"statistical": stat_side, "predictive_ai": ai_side},
                "technical_signal_alignment": technical_alignment,
                "dxy_pair_alignment": dxy_signal_alignment,
                "directional_research_vote_enabled": False,
                "nonlinear_signal_block_enabled": False,
                "note": "این لایه‌ها برای تشخیص کیفیت و تعارض‌اند؛ تا آزمون آینده‌نگر، منطق ورود هسته‌های اصلی را تغییر نمی‌دهند."
            },
        }
        result["research_forecasts"] = {
            "probabilistic": stats_symbol,
            "predictive_ai": ai_symbol,
            "composite_brain": composite_brain,
        }
        result["predictive_brain"] = composite_brain

    ready_ids = {str(core.get("id") or core.get("name"))
                  for result in symbols.values()
                  for core in (result.get("eight_core") or {}).get("cores", [])
                  if str(core.get("status", "")).upper() in {"SIGNAL", "AVAILABLE", "READY", "CLEAR"}}
    ready_by_symbol = {symbol: sum(1 for core in (result.get("eight_core") or {}).get("cores", [])
                                   if str(core.get("status", "")).upper() in {"SIGNAL", "AVAILABLE", "READY", "CLEAR"})
                       for symbol, result in symbols.items()}
    ready_observations = sum(ready_by_symbol.values())
    return {
        "version": "elia-eight-core-v1.2",
        "core_count": 8,
        "connected_core_count": 8,
        "ready_core_count": min(8, len(ready_ids)),
        "ready_core_count_by_symbol": ready_by_symbol,
        "ready_core_observations_total": ready_observations,
        "forecast_engines": {
            "probabilistic": statistical.get("state", "WAIT"),
            "predictive_ai": predictive.get("state", "SILENCE"),
        },
        "execution_enabled": False,
    }
