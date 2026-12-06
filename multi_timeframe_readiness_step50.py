"""Step 50: timeframe-specific readiness for scalp and swing analysis."""
from __future__ import annotations
from typing import Any
from candle_quality_gate_step49 import validate_candle_series

REQUIRED = {"SCALP": ("M5", "M15"), "SWING": ("H1", "H4", "D1")}


class MultiTimeframeReadiness:
    def __init__(self, *, min_bars: dict[str, int] | None = None,
                 max_age_ms: dict[str, int] | None = None):
        self.min_bars = min_bars or {"M5": 20, "M15": 20, "H1": 20, "H4": 20, "D1": 20}
        self.max_age_ms = max_age_ms or {}

    def evaluate(self, candles: Any, *, now_utc_ms: int) -> dict[str, Any]:
        if not isinstance(candles, dict):
            return {"SCALP": self._wait("CANDLE_MAP_INVALID"),
                    "SWING": self._wait("CANDLE_MAP_INVALID"),
                    "signal_eligible": False, "execution_enabled": False}
        reports: dict[str, Any] = {}
        for mode, frames in REQUIRED.items():
            frame_reports = {}
            for tf in frames:
                frame_reports[tf] = validate_candle_series(
                    candles.get(tf), timeframe=tf, now_utc_ms=now_utc_ms,
                    min_bars=self.min_bars.get(tf, 20),
                    max_age_ms=self.max_age_ms.get(tf))
            ready = all(r["status"] == "PASS" for r in frame_reports.values())
            reports[mode] = {"status": "READY" if ready else "WAIT",
                             "timeframes": frame_reports,
                             "reasons": [] if ready else [f"{tf}:{reason}" for tf, report in frame_reports.items()
                                                            for reason in report["reasons"]]}
        reports["signal_eligible"] = False
        reports["execution_enabled"] = False
        return reports

    @staticmethod
    def _wait(reason: str) -> dict[str, Any]:
        return {"status": "WAIT", "timeframes": {}, "reasons": [reason]}
