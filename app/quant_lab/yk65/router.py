"""Independent YK65 API and page routes.

YK65 owns all numerical forecasting, wave/path outputs and its own immutable
forecast ledger. It reads the shared ELIA QUANT cache read-only.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..shared_market_snapshot import _shared_quant_snapshot
from .research_engines import run_research_engines, _validated_bars
from .turning_point_forecast import bootstrap_path_extrema
from .forecast_ledger import record_forecast, record_outcome, list_forecasts, ledger_status
from .turning_point_labels import label_future_path_extrema, LABEL_POLICY_VERSION

router = APIRouter(tags=["YK65 independent numerical research"])
MOBILE_DIR = Path(__file__).resolve().parents[1] / "mobile"


@router.get("/yk65", include_in_schema=False, name="yk65_page")
def yk65_page():
    return FileResponse(MOBILE_DIR / "yk65.html")


@router.get("/api/yk65/research-engines", name="yk65_research_engines")
def yk65_research_engines() -> dict:
    snapshot, market = _shared_quant_snapshot()
    outputs = run_research_engines(snapshot)
    return {
        "module": "YK65", "engine_count": 8, "output_count": len(outputs),
        "state": "RESEARCH_SHADOW" if snapshot and snapshot.get("data_valid") is True else "WAIT_DATA",
        "scientific_status": "NOT_VALIDATED", "outputs": outputs,
        "market_data": {"provider": market.get("provider"),
                        "snapshot_id": market.get("snapshot_id"), "read_only": True},
        "execution_enabled": False, "can_modify_elia_quant_signals": False,
    }


@router.post("/api/yk65/forecasts/first-slice", name="yk65_create_forecast")
def yk65_create_first_slice_forecast(
    symbol: str = "EURUSD", horizon: str = "SCALP", horizon_steps: int = 12
) -> dict:
    """Freeze a point-in-time forecast for either YK65 symbol and horizon."""
    symbol, horizon = symbol.upper(), horizon.upper()
    frames = {"SCALP": ("M5", 300_000), "SWING": ("H1", 3_600_000),
              "MULTI_DAY": ("H4", 14_400_000)}
    if symbol not in {"EURUSD", "GBPUSD"} or horizon not in frames:
        raise HTTPException(status_code=422, detail="UNSUPPORTED_YK65_SYMBOL_OR_HORIZON")
    if not isinstance(horizon_steps, int) or isinstance(horizon_steps, bool) or not 1 <= horizon_steps <= 240:
        raise HTTPException(status_code=422, detail="INVALID_FORECAST_HORIZON_STEPS")
    timeframe, frame_ms = frames[horizon]
    snapshot, market = _shared_quant_snapshot()
    if not snapshot or snapshot.get("provider") != "ELIA_QUANT_SHARED_READ_ONLY":
        raise HTTPException(status_code=503, detail="ELIA_QUANT_SHARED_MARKET_DATA_NOT_READY")
    quote = (market.get("quotes") or {}).get(symbol) or {}
    if quote.get("state") != "FRESH":
        raise HTTPException(status_code=503, detail=f"{symbol}_FRESH_SHARED_QUOTE_NOT_READY")
    bars = _validated_bars(snapshot, symbol, timeframe)
    if not bars:
        raise HTTPException(status_code=503, detail=f"{symbol}_{timeframe}_CLOSED_BARS_NOT_READY")
    cutoff = int(bars[-1]["ts"] + frame_ms)
    received = int(snapshot["received_at_ms"])
    if cutoff > received:
        raise HTTPException(status_code=409, detail=f"LATEST_{timeframe}_BAR_NOT_CONFIRMED_CLOSED_AT_RECEIPT")
    try:
        forecast = bootstrap_path_extrema(
            bars, horizon_steps, frame_ms=frame_ms,
            snapshot_id=str(snapshot["snapshot_id"]), simulations=512,
        )
        saved = record_forecast(
            symbol=symbol, horizon=horizon, timeframe=timeframe,
            snapshot_id=str(snapshot["snapshot_id"]), data_cutoff_ts_ms=cutoff,
            data_received_at_ms=received, bars=bars, forecast=forecast,
            horizon_steps=horizon_steps, frame_ms=frame_ms,
            model_version="1.0.2-research-baseline",
            config={"bootstrap_sampling": "EMPIRICAL_BOOTSTRAP_PATH_EXTREMA",
                    "simulation_count": 512, "no_trade": True},
        )
    except (ValueError, TypeError, ArithmeticError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {
        "module": "YK65", "state": saved["state"], "forecast_record": saved,
        "forecast": forecast,
        "market_data": {"provider": "ELIA_QUANT_SHARED_READ_ONLY",
                        "snapshot_id": snapshot["snapshot_id"],
                        "data_cutoff_ts_ms": cutoff, "data_received_at_ms": received,
                        "read_only": True},
        "scientific_status": "RESEARCH_BASELINE_NOT_VALIDATED",
        "execution_enabled": False, "can_modify_elia_quant_signals": False,
    }


@router.post("/api/yk65/forecasts/{forecast_id}/validate", name="yk65_validate_forecast_outcome")
def yk65_validate_forecast_outcome(forecast_id: str) -> dict:
    try:
        item = None
        for candidate_symbol in ("EURUSD", "GBPUSD"):
            records = list_forecasts(limit=200, symbol=candidate_symbol)
            item = next((entry for entry in records["items"] if entry["forecast_id"] == forecast_id), None)
            if item is not None:
                break
        if item is None:
            raise HTTPException(status_code=404, detail="FORECAST_NOT_FOUND")
        if item.get("outcome") is not None:
            return {"state": "ALREADY_VALIDATED", "forecast_id": forecast_id,
                    "result_validation": item.get("result_validation"),
                    "outcome_sha256": item.get("outcome_sha256"), "execution_enabled": False}
        snapshot, _market = _shared_quant_snapshot()
        if not snapshot or snapshot.get("provider") != "ELIA_QUANT_SHARED_READ_ONLY":
            raise HTTPException(status_code=503, detail="ELIA_QUANT_SHARED_MARKET_DATA_NOT_READY")
        bars = _validated_bars(snapshot, item["symbol"], item["timeframe"])
        if not bars:
            raise HTTPException(status_code=503, detail=f"{item['symbol']}_{item['timeframe']}_FUTURE_BARS_NOT_READY")
        origin = int(item["data_cutoff_ts_ms"])
        future = [bar for bar in bars if int(bar["ts"]) >= origin]
        if len(future) < int(item["horizon_steps"]):
            raise HTTPException(status_code=409, detail="FUTURE_WINDOW_INCOMPLETE")
        future = future[:int(item["horizon_steps"])]
        observed = int(snapshot.get("received_at_ms") or 0)
        outcome = label_future_path_extrema(
            future, forecast_origin_close_ts_ms=origin,
            horizon_steps=int(item["horizon_steps"]), frame_ms=int(item["frame_ms"]),
            observed_through_ts_ms=observed,
        )
        saved = record_outcome(
            forecast_id=forecast_id, observed_through_ts_ms=observed,
            label_policy_version=LABEL_POLICY_VERSION, outcome=outcome,
        )
        refreshed = next(entry for entry in list_forecasts(limit=200, symbol=item["symbol"])["items"]
                         if entry["forecast_id"] == forecast_id)
        return {"state": saved["state"], "forecast_id": forecast_id,
                "outcome_record": saved, "result_validation": refreshed["result_validation"],
                "market_data": {"provider": "ELIA_QUANT_SHARED_READ_ONLY",
                                "snapshot_id": snapshot.get("snapshot_id"),
                                "observed_through_ts_ms": observed, "read_only": True},
                "execution_enabled": False}
    except HTTPException:
        raise
    except ValueError as exc:
        detail = str(exc)
        status = 409 if detail in {"FUTURE_WINDOW_INCOMPLETE", "FUTURE_WINDOW_NOT_CLOSED"} else 422
        raise HTTPException(status_code=status, detail=detail)


@router.get("/api/yk65/forecasts", name="yk65_forecast_ledger")
def yk65_forecast_ledger(limit: int = 50, symbol: str | None = None, horizon: str | None = None) -> dict:
    try:
        ledger = list_forecasts(limit=limit, symbol=symbol)
        if horizon:
            ledger["items"] = [item for item in ledger["items"] if item["horizon"] == horizon.upper()]
            ledger["count"] = len(ledger["items"])
        return {"module": "YK65", **ledger,
                "ledger": ledger_status(), "scientific_status": "RESEARCH_BASELINE_NOT_VALIDATED",
                "execution_enabled": False}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
