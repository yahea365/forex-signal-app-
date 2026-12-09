"""Standalone ELIA QUANT research API; intentionally isolated from production ELIA routes."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Any
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
APP_DIR = ROOT / "app"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from .engine import forecast_snapshot, MODEL_VERSION

app = FastAPI(title="ELIA QUANT Research API", version=MODEL_VERSION,
              description="Independent research forecasts only; no trading or broker execution.")


class SnapshotRequest(BaseModel):
    snapshot: dict[str, Any] = Field(default_factory=dict)


@app.post("/api/quant/eight-core")
def eight_core_analysis(request: SnapshotRequest) -> dict[str, Any]:
    """Run the copied eight-core signal/research stack in this isolated service.

    It consumes the same audited snapshot contract as ELIA TRADE, but remains
    research-only here: no broker access, no orders, and no production writes.
    """
    try:
        try:
            from app.elia_v3_adapter import run_v3
        except ImportError:
            from elia_v3_adapter import run_v3
        result = run_v3(request.snapshot)
        result["service"] = "ELIA_QUANT"
        result["comparison_mode"] = "SHADOW_ONLY"
        result["execution_enabled"] = False
        return result
    except Exception as exc:
        raise HTTPException(status_code=422,
                            detail=f"Eight-core analysis unavailable: {type(exc).__name__}") from exc


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "elia-quant", "model_version": MODEL_VERSION,
            "execution_enabled": False}


@app.post("/api/quant/forecast")
def forecast(request: SnapshotRequest) -> dict[str, Any]:
    try:
        return forecast_snapshot(request.snapshot)
    except Exception as exc:
        # Fail closed: API errors never turn into a trade instruction.
        raise HTTPException(status_code=422, detail=f"Forecast unavailable: {type(exc).__name__}") from exc
