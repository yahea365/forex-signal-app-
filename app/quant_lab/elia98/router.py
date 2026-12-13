"""Isolated, read-only API for the optional ELIA 98 module inside ELIA QUANT.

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
from .market_data import BiQuoteMarketData, MarketDataError
from .research_manifest import get_research_manifest

router = APIRouter(tags=["ELIA 98 isolated module"])
MOBILE_DIR = Path(__file__).resolve().parents[1] / "mobile"
MARKET_DATA = BiQuoteMarketData()
_last_snapshot: dict[str, Any] | None = None


def build_status() -> dict:
    """Return original ELIA 98 engine registry and its 48 independent WAIT slots."""
    now_ms = int(time.time() * 1000)
    snapshot = _last_snapshot
    data_valid = bool(snapshot and snapshot.get("data_valid") is True)
    snapshot_id = snapshot.get("snapshot_id") if data_valid else None
    outputs = run_all_engines(snapshot) if snapshot else run_all_engines({"data_valid": False})
    registry = [
        {"engine_id": engine_id, "name": name, "independent": True,
         "enabled": True, "implementation_status": "IMPLEMENTED",
         "evaluation_status": "EXECUTED_ON_EACH_VALID_SNAPSHOT",
         "identity_status": "NEW_OPERATIONAL_STRATEGY_NOT_HISTORICAL_METHOD",
         "method_mapping_status": "NOT_CLAIMED", "method_ids": [],
         "execution_enabled": False}
        for engine_id, name, _ in ENGINES
    ]
    decisions = build_decisions(engine_outputs=outputs, data_valid=data_valid)
    market = MARKET_DATA.status()
    return {
        "module": "ELIA 98",
        "module_version": "1.1.0-eight-engines",
        "state": "WAIT_DATA" if not data_valid else "EIGHT_ENGINES_EXECUTED",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "engine_count": len(registry),
        "output_count": len(outputs),
        "engines": registry,
        "outputs": outputs,
        "decisions": decisions,
        "market_data": {
            "provider": "BiQuote",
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
        "engine_evaluations": sum(1 for item in outputs if item.get("evaluated")),
        "active_engine_count": len(registry),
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
    """Fetch only current public BiQuote quotes; no writes and no ELIA QUANT coupling."""
    MARKET_DATA.fetch_quotes()
    status = MARKET_DATA.status()
    return {
        "provider": "BiQuote",
        "state": status.get("state"),
        "quotes": status.get("quotes", {}),
        "read_only": True,
        "execution_enabled": False,
    }


@router.get("/api/elia98/market-snapshot", name="elia98_market_snapshot")
def elia98_market_snapshot() -> dict:
    """Fetch and validate quotes, closed candles, DXY and calendar from BiQuote."""
    global _last_snapshot
    try:
        snapshot = MARKET_DATA.fetch_snapshot()
    except MarketDataError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    _last_snapshot = snapshot
    status = MARKET_DATA.status()
    return {
        "provider": "BiQuote",
        "snapshot_id": snapshot.get("snapshot_id"),
        "data_valid": snapshot.get("data_valid") is True,
        "quotes": status.get("quotes", {}),
        "candles": status.get("candles", {}),
        "dxy": status.get("dxy"),
        "news": status.get("news"),
        "received_at_ms": snapshot.get("received_at_ms"),
        "read_only": True,
        "execution_enabled": False,
    }


@router.get("/elia98", include_in_schema=False, name="elia98_page")
def elia98_page():
    return FileResponse(MOBILE_DIR / "elia98.html")
