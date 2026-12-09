"""Standalone ELIA QUANT research API; intentionally isolated from production ELIA routes."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Any

from .engine import forecast_snapshot, MODEL_VERSION

app = FastAPI(title="ELIA QUANT Research API", version=MODEL_VERSION,
              description="Independent research forecasts only; no trading or broker execution.")


class SnapshotRequest(BaseModel):
    snapshot: dict[str, Any] = Field(default_factory=dict)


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
