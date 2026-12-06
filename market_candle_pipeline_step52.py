"""Step 52: normalize and gate all supported candle frames without synthesis."""
from __future__ import annotations
from typing import Any
from candle_quality_gate_step49 import TIMEFRAME_MS, validate_candle_series


class MarketCandlePipeline:
    def __init__(self, *, min_bars: dict[str, int] | None = None,
                 max_age_ms: dict[str, int] | None = None):
        self.min_bars = min_bars or {tf: 2 for tf in TIMEFRAME_MS}
        self.max_age_ms = max_age_ms or {}

    def process(self, *, symbol: str, bars: Any, now_utc_ms: int) -> dict[str, Any]:
        normalized = symbol.upper() if isinstance(symbol, str) else ""
        if normalized not in {"EURUSD", "GBPUSD"}:
            raise ValueError("unsupported symbol")
        if not isinstance(bars, dict):
            return {"symbol": normalized, "status": "WAIT", "timeframes": {},
                    "signal_eligible": False, "execution_enabled": False}
        reports = {tf: validate_candle_series(
            bars.get(tf), timeframe=tf, now_utc_ms=now_utc_ms,
            min_bars=self.min_bars.get(tf, 2), max_age_ms=self.max_age_ms.get(tf))
            for tf in TIMEFRAME_MS}
        all_ok = all(report["status"] == "PASS" for report in reports.values())
        return {"symbol": normalized, "status": "HEALTHY" if all_ok else "WAIT",
                "timeframes": reports, "signal_eligible": False,
                "execution_enabled": False,
                "note": "Validation only; no candle is synthesized and no signal is generated."}
