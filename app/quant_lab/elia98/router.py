"""Independent, read-only APIs for ELIA 98 and YK65 inside ELIA QUANT.

This router does not import ELIA QUANT signal engines, modify its signal/history
stores, or expose order execution. The original ELIA 98 engine contracts remain
WAIT-only until historical identities, METHOD mappings and implementations pass
their own evidence and acceptance gates.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .engine_contracts import build_decisions
from .strategies import ENGINES, run_all_engines
from .macro_context import annotate_engine_outputs
from .research_manifest import get_research_manifest
from ..yk65.research_engines import run_research_engines
from .turning_point_forecast import bootstrap_path_extrema
from .forecast_ledger import record_forecast, record_outcome, list_forecasts, ledger_status
from .turning_point_labels import label_future_path_extrema, LABEL_POLICY_VERSION

router = APIRouter(tags=["ELIA 98 and YK65 independent research modules"])
MOBILE_DIR = Path(__file__).resolve().parents[1] / "mobile"
# Both research projects read the ELIA QUANT in-process market cache read-only.
# Import is lazy to avoid api.py -> router.py startup import recursion.


def _shared_quant_snapshot(cache: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    try:
        if cache is None:
            from .. import api as quant_api
            cache = getattr(quant_api, "_market_cache", {}) or {}
        source = cache.get("snapshot")
        report = cache.get("report") if isinstance(cache.get("report"), dict) else {}
        received = cache.get("updated_at_ms") or (source or {}).get("now_ms")
        if not isinstance(source, dict) or not isinstance(received, int):
            return None, {"state": "WAIT", "reason": "ELIA_QUANT_SHARED_SNAPSHOT_UNAVAILABLE",
                          "read_only": True, "execution_enabled": False}
        bars_root = source.get("bars") if isinstance(source.get("bars"), dict) else {}
        pair_bars = {symbol: (bars_root.get(symbol) or {}) for symbol in ("EURUSD", "GBPUSD")}
        quotes_root = source.get("quotes") if isinstance(source.get("quotes"), dict) else {}
        pair_quotes = {symbol: quotes_root[symbol] for symbol in ("EURUSD", "GBPUSD")
                       if isinstance(quotes_root.get(symbol), dict)}
        all_candles = report.get("candles") if isinstance(report.get("candles"), dict) else {}
        all_quotes = report.get("quotes") if isinstance(report.get("quotes"), dict) else {}
        candle_report = {symbol: all_candles.get(symbol, {}) for symbol in ("EURUSD", "GBPUSD")}
        quote_report = {symbol: all_quotes.get(symbol, {}) for symbol in ("EURUSD", "GBPUSD")}
        candles_ready = all(
            isinstance(pair_bars.get(symbol, {}).get(frame), list)
            and len(pair_bars.get(symbol, {}).get(frame)) >= 60
            for symbol in ("EURUSD", "GBPUSD")
            for frame in ("M5", "M15", "H1", "H4", "D1")
        )
        quotes_ready = all(
            symbol in pair_quotes and
            (quote_report.get(symbol) or {}).get("state") == "FRESH"
            for symbol in ("EURUSD", "GBPUSD")
        )
        normalized = {
            "provider": "ELIA_QUANT_SHARED_READ_ONLY",
            "snapshot_id": str(cache.get("updated_at_ms") or received),
            "received_at_ms": int(received),
            "quotes": pair_quotes,
            "bars": pair_bars,
            "dxy": source.get("dxy") if isinstance(source.get("dxy"), dict) else {},
            "news": source.get("news") if isinstance(source.get("news"), dict) else {},
            "data_valid": bool(quotes_ready and candles_ready),
            "execution_enabled": False,
            "read_only": True,
        }
        status = {
            "state": "READY" if normalized["data_valid"] else "PARTIAL",
            "provider": "ELIA_QUANT_SHARED_READ_ONLY",
            "quotes": quote_report,
            "candles": candle_report,
            "dxy": (report.get("context") or {}).get("dxy", {}).get("state", "unknown"),
            "news": (report.get("context") or {}).get("news", {}).get("state", "unknown"),
            "snapshot_id": normalized["snapshot_id"],
            "last_success_ms": received,
            "read_only": True,
            "execution_enabled": False,
        }
        return normalized, status
    except Exception as exc:
        return None, {"state": "WAIT", "reason": type(exc).__name__,
                      "read_only": True, "execution_enabled": False}


def _elia98_validated_bars(snapshot: dict, symbol: str, frame: str) -> list[dict] | None:
    """ELIA 98's own completed-bar validator; deliberately independent of YK65."""
    root = snapshot.get("bars")
    symbol_root = root.get(symbol) if isinstance(root, dict) else None
    rows = symbol_root.get(frame) if isinstance(symbol_root, dict) else None
    if not isinstance(rows, list) or len(rows) < 60:
        return None
    out = []
    previous_ts = -1
    for row in rows:
        if not isinstance(row, dict):
            return None
        ts = row.get("ts")
        values = [row.get(key) for key in ("open", "high", "low", "close")]
        if not isinstance(ts, int) or isinstance(ts, bool) or ts <= previous_ts:
            return None
        if row.get("complete") is False:
            return None
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool)
                   and value > 0 and value == value and abs(value) != float("inf")
                   for value in values):
            return None
        op, high, low, close = map(float, values)
        if low > min(op, close) or high < max(op, close) or low > high:
            return None
        previous_ts = ts
        out.append({"ts": ts, "open": op, "high": high, "low": low, "close": close})
    return out


def build_status() -> dict:
    """Evaluate eight independent prototype engines in isolated research-shadow mode."""
    now_ms = int(time.time() * 1000)
    snapshot, market = _shared_quant_snapshot()
    data_valid = bool(snapshot and snapshot.get("data_valid") is True)
    snapshot_id = snapshot.get("snapshot_id") if data_valid else None
    # Run all eight prototype engines in isolated shadow mode on the exact shared snapshot.
    # Their outputs are research candidates only; decision aggregation and execution remain disabled.
    outputs = run_all_engines(snapshot or {"data_valid": False})
    outputs = annotate_engine_outputs(outputs, snapshot or {})
    registry = [
        {
            "engine_id": engine_id,
            "name": name,
            "independent": True,
            "enabled": True,
            "mode": "RESEARCH_SHADOW",
            "implementation_status": "PROTOTYPE_SHADOW_ACTIVE",
            "identity_status": "NEW_PROTOTYPE_NOT_HISTORICAL_ENGINE",
            "method_mapping_status": "NOT_CLAIMED",
            "method_ids": [],
            "scientific_status": "NOT_VALIDATED",
            "execution_enabled": False,
        }
        for engine_id, name, _key in ENGINES
    ]
    decisions = build_decisions(engine_outputs=outputs, data_valid=data_valid)
    return {
        "module": "ELIA 98",
        "module_version": "1.2.0-research-shadow",
        "state": "SHADOW_RUNNING" if data_valid else "WAIT_DATA",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "engine_count": len(registry),
        "registered_engine_count": len(registry),
        "active_engine_count": len(registry),
        "engine_mode": "RESEARCH_SHADOW_ONLY",
        "output_count": len(outputs),
        "engines": registry,
        "outputs": outputs,
        "decisions": decisions,
        "market_data": {
            "provider": "ELIA_QUANT_SHARED_READ_ONLY",
            "state": market.get("state", "not_checked"),
            "quotes": market.get("quotes", {}),
            "candles": market.get("candles", {}),
            "dxy": market.get("dxy", "not_checked"),
            "news": market.get("news", "not_checked"),
            "snapshot_id": market.get("snapshot_id"),
            "last_success_ms": market.get("last_success_ms"),
            "read_only": True,
        },
        "data_valid": data_valid,
        "signal_store": "ELIA98_ONLY_NOT_CONNECTED",
        "engine_evaluations": sum(1 for item in outputs if item.get("evaluated") is True),
        "shadow_mode": True,
        "execution_enabled": False,
        "can_modify_elia_quant_signals": False,
    }



@router.get("/api/elia98/research-manifest", name="elia98_research_manifest")
def elia98_research_manifest() -> dict:
    """Expose the complete traceable research/audit ledger without mutating state."""
    return get_research_manifest()


@router.get("/api/elia98/research-architecture", name="elia98_research_architecture")
def elia98_research_architecture() -> dict:
    """Expose the 12x5, 12x12 and individual 70-method ledgers."""
    from .research_architecture import get_research_architecture
    return get_research_architecture()


@router.get("/api/elia98/status", name="elia98_status")
def elia98_status() -> dict:
    return build_status()


@router.get("/api/elia98/market-status", name="elia98_market_status")
def elia98_market_status() -> dict:
    """Read the exact shared ELIA QUANT cache; never fetch a parallel feed."""
    _snapshot, status = _shared_quant_snapshot()
    return {
        "provider": "ELIA_QUANT_SHARED_READ_ONLY",
        "state": status.get("state", "WAIT"),
        "quotes": status.get("quotes", {}),
        "reason": status.get("reason"),
        "read_only": True,
        "execution_enabled": False,
    }


@router.get("/api/elia98/market-snapshot", name="elia98_market_snapshot")
def elia98_market_snapshot() -> dict:
    """Expose the current ELIA QUANT read-only cache without a second provider poll."""
    snapshot, status = _shared_quant_snapshot()
    if snapshot is None:
        raise HTTPException(status_code=503, detail=status.get("reason", "ELIA_QUANT_SHARED_SNAPSHOT_UNAVAILABLE"))
    return {
        "provider": snapshot.get("provider"),
        "snapshot_id": snapshot.get("snapshot_id"),
        "data_valid": snapshot.get("data_valid") is True,
        "quotes": snapshot.get("quotes", {}),
        "candles": status.get("candles", {}),
        "dxy": snapshot.get("dxy"),
        "news": snapshot.get("news"),
        "received_at_ms": snapshot.get("received_at_ms"),
        "read_only": True,
        "execution_enabled": False,
    }


@router.get("/yk65", include_in_schema=False, name="yk65_page")
def yk65_page():
    return FileResponse(MOBILE_DIR / "yk65.html")


@router.get("/elia98", include_in_schema=False, name="elia98_page")
def elia98_page():
    return FileResponse(MOBILE_DIR / "elia98.html")


@router.get("/api/yk65/research-engines", name="yk65_research_engines")
@router.get("/api/elia98/research-engines", name="elia98_research_engines_legacy")
def elia98_research_engines() -> dict:
    """Run the eight isolated YK65 diagnostics on the shared read-only snapshot."""
    snapshot, market = _shared_quant_snapshot()
    outputs = run_research_engines(snapshot)
    return {
        "module": "YK65",
        "engine_count": 8,
        "output_count": len(outputs),
        "state": "RESEARCH_SHADOW" if snapshot and snapshot.get("data_valid") is True else "WAIT_DATA",
        "scientific_status": "NOT_VALIDATED",
        "outputs": outputs,
        "market_data": {
            "provider": market.get("provider"),
            "snapshot_id": market.get("snapshot_id"),
            "read_only": True,
        },
        "execution_enabled": False,
        "can_modify_elia_quant_signals": False,
    }



@router.post("/api/elia98/forecasts/first-slice", name="elia98_create_first_slice_forecast")
def elia98_create_first_slice_forecast() -> dict:
    """Freeze one EURUSD SCALP/M5 future-extrema research forecast from shared data."""
    snapshot, market = _shared_quant_snapshot()
    if not snapshot or snapshot.get("provider") != "ELIA_QUANT_SHARED_READ_ONLY":
        raise HTTPException(status_code=503, detail="ELIA_QUANT_SHARED_MARKET_DATA_NOT_READY")
    eurusd_quote = (market.get("quotes") or {}).get("EURUSD") or {}
    if eurusd_quote.get("state") != "FRESH":
        raise HTTPException(status_code=503, detail="EURUSD_FRESH_SHARED_QUOTE_NOT_READY")
    # Validate only the inputs required by this pre-registered EURUSD/M5 slice.
    # Other symbols/timeframes remain relevant to the broader module, not this experiment.
    slice_snapshot = {**snapshot, "data_valid": True}
    bars = _elia98_validated_bars(slice_snapshot, "EURUSD", "M5")
    if not bars:
        raise HTTPException(status_code=503, detail="EURUSD_M5_CLOSED_BARS_NOT_READY")
    frame_ms = 300_000
    horizon_steps = 12
    data_cutoff_ts_ms = int(bars[-1]["ts"] + frame_ms)
    received_at_ms = int(snapshot["received_at_ms"])
    if data_cutoff_ts_ms > received_at_ms:
        raise HTTPException(status_code=409, detail="LATEST_M5_BAR_NOT_CONFIRMED_CLOSED_AT_RECEIPT")
    try:
        forecast = bootstrap_path_extrema(
            bars, horizon_steps, frame_ms=frame_ms,
            snapshot_id=str(snapshot["snapshot_id"]), simulations=512,
        )
        saved = record_forecast(
            symbol="EURUSD", horizon="SCALP", timeframe="M5",
            snapshot_id=str(snapshot["snapshot_id"]),
            data_cutoff_ts_ms=data_cutoff_ts_ms,
            data_received_at_ms=received_at_ms,
            bars=bars, forecast=forecast, horizon_steps=horizon_steps,
            frame_ms=frame_ms, model_version="1.0.0-research-baseline",
            config={"bootstrap_sampling": "EMPIRICAL_OHLC_TUPLE_IID",
                    "simulation_count": 512, "no_trade": True},
        )
    except (ValueError, TypeError, ArithmeticError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {
        "module": "ELIA 98",
        "state": saved["state"],
        "forecast_record": saved,
        "forecast": forecast,
        "market_data": {
            "provider": "ELIA_QUANT_SHARED_READ_ONLY",
            "snapshot_id": snapshot["snapshot_id"],
            "data_cutoff_ts_ms": data_cutoff_ts_ms,
            "data_received_at_ms": received_at_ms,
            "read_only": True,
        },
        "scientific_status": "RESEARCH_BASELINE_NOT_VALIDATED",
        "execution_enabled": False,
        "can_modify_elia_quant_signals": False,
    }



@router.post("/api/elia98/forecasts/{forecast_id}/validate", name="elia98_validate_forecast_outcome")
def elia98_validate_forecast_outcome(forecast_id: str) -> dict:
    """Attach realized future-path extrema after the full registered window closes."""
    try:
        records = list_forecasts(limit=200, symbol="EURUSD")
        item = next((entry for entry in records["items"] if entry["forecast_id"] == forecast_id), None)
        if item is None:
            raise HTTPException(status_code=404, detail="FORECAST_NOT_FOUND")
        if item.get("outcome") is not None:
            return {
                "state": "ALREADY_VALIDATED",
                "forecast_id": forecast_id,
                "result_validation": item.get("result_validation"),
                "outcome_sha256": item.get("outcome_sha256"),
                "execution_enabled": False,
            }
        snapshot, market = _shared_quant_snapshot()
        if not snapshot or snapshot.get("provider") != "ELIA_QUANT_SHARED_READ_ONLY":
            raise HTTPException(status_code=503, detail="ELIA_QUANT_SHARED_MARKET_DATA_NOT_READY")
        slice_snapshot = {**snapshot, "data_valid": True}
        bars = _elia98_validated_bars(slice_snapshot, "EURUSD", item["timeframe"])
        if not bars:
            raise HTTPException(status_code=503, detail="EURUSD_FUTURE_BARS_NOT_READY")
        origin = int(item["data_cutoff_ts_ms"])
        future = [bar for bar in bars if int(bar["ts"]) >= origin]
        if len(future) < int(item["horizon_steps"]):
            raise HTTPException(status_code=409, detail="FUTURE_WINDOW_INCOMPLETE")
        future = future[:int(item["horizon_steps"])]
        observed = int(snapshot.get("received_at_ms") or 0)
        try:
            outcome = label_future_path_extrema(
                future, forecast_origin_close_ts_ms=origin,
                horizon_steps=int(item["horizon_steps"]),
                frame_ms=int(item["frame_ms"]),
                observed_through_ts_ms=observed,
            )
            saved = record_outcome(
                forecast_id=forecast_id, observed_through_ts_ms=observed,
                label_policy_version=LABEL_POLICY_VERSION, outcome=outcome,
            )
        except ValueError as exc:
            detail = str(exc)
            status = 409 if detail in {"FUTURE_WINDOW_INCOMPLETE", "FUTURE_WINDOW_NOT_CLOSED"} else 422
            raise HTTPException(status_code=status, detail=detail)
        refreshed = next(
            entry for entry in list_forecasts(limit=200, symbol="EURUSD")["items"]
            if entry["forecast_id"] == forecast_id
        )
        return {
            "state": saved["state"], "forecast_id": forecast_id,
            "outcome_record": saved,
            "result_validation": refreshed["result_validation"],
            "market_data": {
                "provider": "ELIA_QUANT_SHARED_READ_ONLY",
                "snapshot_id": snapshot.get("snapshot_id"),
                "observed_through_ts_ms": observed, "read_only": True,
            },
            "execution_enabled": False,
        }
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/api/elia98/forecasts", name="elia98_forecast_ledger")
def elia98_forecast_ledger(limit: int = 50) -> dict:
    """Read immutable ELIA98 forecasts; does not trigger a new forecast."""
    try:
        return {
            "module": "ELIA 98",
            **list_forecasts(limit=limit, symbol="EURUSD"),
            "ledger": ledger_status(),
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
