"""Eight-core Elia Trade orchestration.

Four technical setup engines, two independent research forecast engines, and
two timestamp-validated macro/event context engines. Forecast/context cores are
never mixed into a simple majority vote or used to manufacture trade signals.
No order execution is possible here.
"""
from __future__ import annotations

from typing import Any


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

    # Research models receive accumulated closed OHLC history only. DXY/news
    # remain separate context cores and never become forecast votes.
    try:
        from forecast_calibration import merge_persisted_market_history
    except ImportError:
        from .forecast_calibration import merge_persisted_market_history
    try:
        forecast_input = merge_persisted_market_history(snapshot)
    except Exception:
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

        statistical_core = {
            "id": "probabilistic_forecast", "name": "Probabilistic Forecast",
            "type": "research_forecast", "status": _state(stats_symbol),
            "calibration": stats_symbol.get("calibration", "NOT_CALIBRATED"),
            "reason": stats_symbol.get("reason"),
            "horizons": stats_symbol.get("horizons", {}),
            "warning": "پژوهشی و غیرکالیبره؛ رأی معاملاتی یا احتمال برد نیست.",
        }
        ai_core = {
            "id": "predictive_ai", "name": "Predictive AI",
            "type": "research_forecast", "status": _state(ai_symbol),
            "reason": ai_symbol.get("reason"),
            "horizons": ai_symbol.get("horizons", {}),
            "reversal_risk_pct": ai_symbol.get("reversal_risk_pct"),
            "warning": "SILENCE یعنی مدل در آزمون زمانی مزیت کافی نداشته یا از آستانه اطمینان عبور نکرده؛ موتور متصل است و عمداً پیش‌بینی قطعی نمی‌دهد.",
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
        result["eight_core"] = {
            "version": "elia-eight-core-v1",
            "core_count": 8,
            "connected_core_count": 8,
            "ready_core_count": ready_core_count,
            "cores": cores,
            "technical_signal_count": sum(1 for c in technical_cores if c["independent_signal"]),
            "research_forecasts_vote": False,
            "macro_and_news_vote": False,
            "execution_enabled": False,
            "policy": "فقط چهار موتور فنی ستاپ می‌سازند؛ دو پیش‌بینی پژوهشی و دو زمینه کلان مستقل و غیررأیی هستند.",
        }
        result["research_forecasts"] = {
            "probabilistic": stats_symbol,
            "predictive_ai": ai_symbol,
        }

    return {
        "version": "elia-eight-core-v1",
        "core_count": 8,
        "connected_core_count": 8,
        "ready_core_count": sum(1 for result in symbols.values() for core in (result.get("eight_core") or {}).get("cores", []) if str(core.get("status", "")).upper() in {"SIGNAL", "AVAILABLE", "READY", "CLEAR"}),
        "forecast_engines": {
            "probabilistic": statistical.get("state", "WAIT"),
            "predictive_ai": predictive.get("state", "SILENCE"),
        },
        "execution_enabled": False,
    }
