"""ELIA multi-engine research orchestrator V1.

Combines technical structure, scenario, first-passage analogue and regime
evidence with optional externally timestamped macro/news/index context.
It never fetches provider data, invents missing context, or executes trades.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from app.elia_indicator_v2 import elia_indicator_v2
from app.first_passage_model_v1 import first_passage_forecast
from app.regime_shift_monitor_v1 import regime_shift_monitor


def _context_block(value: Mapping[str, Any] | None, name: str) -> dict:
    if not value:
        return {"state": "NOT_PROVIDED", "source": None, "as_of": None,
                "items": [], "warning": f"{name}_CONTEXT_NOT_CONNECTED"}
    # Require provenance and timestamp; do not treat unverified text as a signal.
    source = value.get("source")
    as_of = value.get("as_of")
    verified = bool(source and as_of and value.get("verified") is True)
    return {
        "state": "AVAILABLE_VERIFIED" if verified else "UNVERIFIED",
        "source": source, "as_of": as_of,
        "items": list(value.get("items", [])) if verified else [],
        "warning": None if verified else f"{name}_PROVENANCE_OR_TIMESTAMP_MISSING",
    }


def elia_multi_engine_v1(
    timeframes: Mapping[str, Sequence[Any]], *,
    spreads: Mapping[str, float] | None = None,
    macro_context: Mapping[str, Any] | None = None,
    news_context: Mapping[str, Any] | None = None,
    indices_context: Mapping[str, Any] | None = None,
    first_passage_horizons: Mapping[str, int] | None = None,
) -> dict:
    """Produce separate trade-setup, forecast and context layers.

    first_passage_horizons maps timeframe names to forward bar horizons.
    Analogue frequencies remain explicitly uncalibrated and never create
    entries. News/macro/index payloads are accepted only with provenance.
    """
    spreads = spreads or {}
    horizons = first_passage_horizons or {"M15": 16, "H1": 24, "H4": 18, "D1": 14}
    technical = elia_indicator_v2(timeframes, spreads=spreads)

    statistical = {}
    regimes = {}
    for tf, horizon in horizons.items():
        bars = timeframes.get(tf)
        if not bars:
            statistical[tf] = {"state": "UNKNOWN", "reason": "TIMEFRAME_MISSING",
                               "calibrated": False, "trade_signal": False}
            regimes[tf] = {"state": "UNKNOWN", "reason": "TIMEFRAME_MISSING",
                           "trade_signal": False}
            continue
        statistical[tf] = first_passage_forecast(
            bars, horizon_bars=int(horizon), min_neighbors=25, neighbors=80)
        regimes[tf] = regime_shift_monitor(bars)

    macro = _context_block(macro_context, "MACRO")
    news = _context_block(news_context, "NEWS")
    indices = _context_block(indices_context, "INDICES")

    # Context feeds are evidence annotations, not directional overrides.
    warnings = []
    for label, block in (("macro", macro), ("news", news), ("indices", indices)):
        if block["state"] != "AVAILABLE_VERIFIED":
            warnings.append(f"{label.upper()}_NOT_VERIFIED_OR_CONNECTED")

    return {
        "engine": "ELIA_MULTI_ENGINE_V1_RESEARCH",
        "technical": technical,
        "statistical_forecasts": statistical,
        "regime_monitor": regimes,
        "fundamental_context": {"macro": macro, "news": news, "indices": indices},
        "warnings": warnings,
        "contract": {
            "signals_are_suggestions_only": True,
            "probabilities_calibrated": False,
            "external_context_can_override_technical_bias": False,
            "closed_bars_only": True,
            "trade_execution": False,
            "orders_sent": 0,
        },
    }
