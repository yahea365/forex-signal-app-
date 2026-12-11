"""Central, validated configuration for ELIA QUANT 1.3.7 governance."""
from __future__ import annotations
from dataclasses import dataclass
import os

@dataclass(frozen=True)
class ReleaseConfig:
    artifact_dir: str = os.environ.get("ELIA_QUANT_MODEL_DIR", "/data/models")
    log_dir: str = os.environ.get("ELIA_QUANT_LOG_DIR", "/data/logs")
    min_candles: int = int(os.environ.get("ELIA_QUANT_MIN_CANDLES", "200"))
    symbols: tuple[str, ...] = ("EURUSD", "GBPUSD", "USDJPY")
    cycles: tuple[str, ...] = ("SCALP", "SWING", "MULTI_DAY")
    models: tuple[str, ...] = ("cnn_bilstm", "xgboost")
    timeframe_by_cycle: tuple[tuple[str, str], ...] = (("SCALP", "M15"), ("SWING", "H1"), ("MULTI_DAY", "D1"))

    def timeframe(self, cycle: str) -> str | None:
        return dict(self.timeframe_by_cycle).get(str(cycle).upper())
