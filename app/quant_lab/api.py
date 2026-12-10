"""Standalone ELIA QUANT research API; intentionally isolated from production ELIA routes.

Ledger routes require X-Elia-Ledger-Key and durable deployments should mount the
SQLite path configured by ELIA_QUANT_LEDGER_DB.
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Any
from pathlib import Path
import sys
import os
import secrets

ROOT = Path(__file__).resolve().parents[2]
APP_DIR = ROOT / "app"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from .engine import forecast_snapshot, MODEL_VERSION
from .forward_ledger import record_forecast, resolve_forecast, ledger_metrics
from .predictive_models import predict_from_trained_artifacts
from .market_bridge import build_readonly_snapshot

app = FastAPI(title="ELIA QUANT Research API", version=MODEL_VERSION,
              description="Independent research forecasts only; no trading or broker execution.")

MOBILE_DIR = Path(__file__).resolve().parent / "mobile"
app.mount("/static", StaticFiles(directory=str(MOBILE_DIR / "static")), name="quant-static")


@app.get("/", include_in_schema=False)
def quant_dashboard():
    """Serve the dedicated ELIA QUANT mobile/web dashboard."""
    return FileResponse(MOBILE_DIR / "index.html")


class SnapshotRequest(BaseModel):
    snapshot: dict[str, Any] = Field(default_factory=dict)


class LedgerRecordRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)


class LedgerResolveRequest(BaseModel):
    outcome_return: float


class ModelPredictRequest(BaseModel):
    snapshot: dict[str, Any] = Field(default_factory=dict)
    symbol: str
    cycle: str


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


@app.get("/api/quant/market-data")
def quant_market_data() -> dict[str, Any]:
    """Fetch a fresh read-only mirror of ELIA TRADE market data for this session."""
    result = build_readonly_snapshot()
    if result.get("state") in ("NOT_CONFIGURED", "INVALID_CONFIGURATION"):
        raise HTTPException(status_code=503, detail=result.get("reason", "منبع داده تنظیم نشده است."))
    return result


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

def _authorize_ledger(x_elia_ledger_key: str | None) -> None:
    expected = os.environ.get("ELIA_QUANT_LEDGER_KEY")
    if not expected or not x_elia_ledger_key or not secrets.compare_digest(expected, x_elia_ledger_key):
        raise HTTPException(status_code=401, detail="Ledger authorization required")


@app.post("/api/quant/ledger/record")
def ledger_record(request: LedgerRecordRequest,
                  x_elia_ledger_key: str | None = Header(default=None)) -> dict[str, Any]:
    """Persist a forecast issued by a caller; no forecast is auto-invented."""
    _authorize_ledger(x_elia_ledger_key)
    result = record_forecast(request.payload)
    if result.get("state") == "INVALID":
        raise HTTPException(status_code=422, detail=result.get("reason"))
    return result


@app.post("/api/quant/ledger/{forecast_id}/resolve")
def ledger_resolve(forecast_id: str, request: LedgerResolveRequest,
                   x_elia_ledger_key: str | None = Header(default=None)) -> dict[str, Any]:
    _authorize_ledger(x_elia_ledger_key)
    result = resolve_forecast(forecast_id, request.outcome_return)
    if result.get("state") == "NOT_FOUND":
        raise HTTPException(status_code=404, detail="Forecast not found")
    if result.get("state") == "INVALID":
        raise HTTPException(status_code=422, detail="Invalid outcome return")
    return result


@app.get("/api/quant/ledger/metrics")
def ledger_get_metrics(x_elia_ledger_key: str | None = Header(default=None)) -> dict[str, Any]:
    _authorize_ledger(x_elia_ledger_key)
    return ledger_metrics()


@app.post("/api/quant/models/predict")
def trained_model_predict(request: ModelPredictRequest) -> dict[str, Any]:
    """Run reviewed offline model artifacts as research-only probability outputs."""
    model_dir=os.environ.get("ELIA_QUANT_MODEL_DIR")
    if not model_dir:
        raise HTTPException(status_code=503,detail="No reviewed model artifact directory configured")
    if request.symbol not in ("EURUSD","GBPUSD") or request.cycle not in ("SCALP","SWING","MULTI_DAY"):
        raise HTTPException(status_code=422,detail="Unsupported symbol or cycle")
    result=predict_from_trained_artifacts(request.snapshot,request.symbol,
                                          request.cycle,model_dir)
    if result.get("state") in ("ARTIFACT_READ_FAILED","MODEL_NOT_FOUND"):
        raise HTTPException(status_code=503,detail=result.get("state"))
    return result

@app.get("/api/quant/diagnostics")
def quant_diagnostics() -> dict[str, Any]:
    """Expose a non-secret readiness report for the ELIA QUANT dashboard."""
    from .predictive_models import model_readiness
    model_dir = os.environ.get("ELIA_QUANT_MODEL_DIR", "").strip()
    model_report = Path(model_dir) / "training_report.json" if model_dir else None
    artifacts_ready = bool(model_report and model_report.is_file())
    training_summary = None
    if artifacts_ready:
        try:
            import json
            report = json.loads(model_report.read_text(encoding="utf-8"))
            training_summary = [
                {"symbol": item.get("symbol"), "cycle": item.get("cycle"),
                 "status": item.get("status"),
                 "cnn_bilstm_trained": bool((item.get("cnn_bilstm") or {}).get("trained")),
                 "cnn_bilstm_inference_eligible": bool((item.get("cnn_bilstm") or {}).get("inference_eligible")),
                 "xgboost_trained": bool((item.get("xgboost") or {}).get("trained")),
                 "xgboost_inference_eligible": bool((item.get("xgboost") or {}).get("inference_eligible"))}
                for item in report.get("results", [])
            ]
        except (OSError, ValueError, TypeError):
            artifacts_ready = False
    return {
        "service": "ELIA_QUANT",
        "api_version": MODEL_VERSION,
        "execution_enabled": False,
        "predictive_models": model_readiness(),
        "reviewed_model_artifacts_configured": artifacts_ready,
        "trained_model_summary": training_summary,
        "ledger_db_configured": bool(os.environ.get("ELIA_QUANT_LEDGER_DB")),
        "elia_trade_readonly_source_configured": bool(os.environ.get("ELIA_TRADE_READONLY_BASE_URL")),
        "automatic_market_data": "read_only_GET_mirror",
        "rate_differential_live_feed_configured": False,
        "market_data_note": "Snapshot باید با timestamp معتبر و منبع داده تأییدشده به API ارسال شود.",
        "warning": "مدل‌های پژوهشی تا بررسی artifact، کالیبراسیون و آزمون زنده رأی معاملاتی نمی‌دهند."
    }

