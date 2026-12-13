"""Read-only API contract for the optional ELIA 98 module.

This package deliberately does not import ELIA QUANT signal engines, write to
its signal/history stores, or expose any order-execution route. Real ELIA 98
algorithms are attached only after their provenance and acceptance tests pass.
"""
from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter
from fastapi.responses import FileResponse
from pathlib import Path

router = APIRouter(tags=["ELIA 98 isolated module"])
MOBILE_DIR = Path(__file__).resolve().parents[1] / "mobile"

ENGINE_IDS = tuple(f"ENGINE-{index:02d}" for index in range(1, 9))
SYMBOLS = ("EURUSD", "GBPUSD")
HORIZONS = ("SCALP", "SWING", "MULTI_DAY")


def build_status() -> dict:
    """Return an honest, non-voting readiness view; never fabricate a signal."""
    now = datetime.now(timezone.utc).isoformat()
    engines = [
        {
            "engine_id": engine_id,
            "state": "WAIT",
            "reason_code": "ALGORITHM_NOT_ATTACHED",
            "algorithm_attached": False,
            "trade_vote": False,
            "execution_enabled": False,
        }
        for engine_id in ENGINE_IDS
    ]
    outputs = [
        {
            "symbol": symbol,
            "horizon": horizon,
            "engine_id": engine_id,
            "state": "WAIT",
            "reason_code": "ALGORITHM_NOT_ATTACHED",
            "trade_vote": False,
            "execution_enabled": False,
        }
        for symbol in SYMBOLS
        for horizon in HORIZONS
        for engine_id in ENGINE_IDS
    ]
    return {
        "module": "ELIA 98",
        "module_version": "0.1.0-isolated-shell",
        "state": "INTEGRATION_PENDING",
        "generated_at": now,
        "engine_count": len(engines),
        "output_count": len(outputs),
        "engines": engines,
        "outputs": outputs,
        "signal_store": "ELIA98_ONLY_NOT_CONNECTED",
        "market_data": "READ_ONLY_NOT_CONNECTED",
        "execution_enabled": False,
        "can_modify_elia_quant_signals": False,
    }


@router.get("/api/elia98/status", name="elia98_status")
def elia98_status() -> dict:
    return build_status()


@router.get("/elia98", include_in_schema=False, name="elia98_page")
def elia98_page():
    return FileResponse(MOBILE_DIR / "elia98.html")
