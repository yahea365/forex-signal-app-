"""Step 51: fail-closed readiness orchestration; this module never creates signals."""
from __future__ import annotations
from typing import Any
from multi_timeframe_readiness_step50 import MultiTimeframeReadiness


class SignalReadinessOrchestrator:
    def __init__(self, candle_gate: MultiTimeframeReadiness | None = None):
        self.candle_gate = candle_gate or MultiTimeframeReadiness()

    def evaluate(self, *, symbol: str, quote_report: dict[str, Any] | None,
                 candles: dict[str, Any] | None, dxy: dict[str, Any] | None,
                 news: dict[str, Any] | None, now_utc_ms: int) -> dict[str, Any]:
        normalized = symbol.upper() if isinstance(symbol, str) else ""
        if normalized not in {"EURUSD", "GBPUSD"}:
            raise ValueError("unsupported symbol")
        candle = self.candle_gate.evaluate(candles, now_utc_ms=now_utc_ms)
        quote_ok = isinstance(quote_report, dict) and quote_report.get("status") == "HEALTHY"
        # HEALTHY from the quote gate is necessary but not sufficient: upstream
        # provider identity and independence must be explicitly verified.
        identity_ok = (isinstance(quote_report, dict)
                       and quote_report.get("provider_identity_verified") is True
                       and quote_report.get("independence_verified") is True)
        dxy_ok = isinstance(dxy, dict) and dxy.get("status") == "HEALTHY" and dxy.get("verified") is True
        news_ok = isinstance(news, dict) and news.get("status") == "HEALTHY" and news.get("verified") is True
        common_reasons = []
        if not quote_ok: common_reasons.append("QUOTE_QUALITY_NOT_HEALTHY")
        if not identity_ok: common_reasons.append("QUOTE_PROVIDER_IDENTITY_OR_INDEPENDENCE_UNVERIFIED")
        if not dxy_ok: common_reasons.append("DXY_NOT_VERIFIED_HEALTHY")
        if not news_ok: common_reasons.append("NEWS_NOT_VERIFIED_HEALTHY")
        result = {"symbol": normalized, "modes": {}, "signal_eligible": False,
                  "execution_enabled": False}
        for mode in ("SCALP", "SWING"):
            reasons = list(common_reasons)
            if candle[mode]["status"] != "READY":
                reasons.append("MULTITIMEFRAME_CANDLES_NOT_READY")
            ready = not reasons
            result["modes"][mode] = {"status": "READY" if ready else "WAIT",
                                     "reasons": reasons,
                                     "candle_readiness": candle[mode]}
        result["signal_eligible"] = any(v["status"] == "READY" for v in result["modes"].values())
        return result
