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
from .macro_context import annotate_engine_outputs
from .research_manifest import get_research_manifest

router = APIRouter(tags=["ELIA 98 isolated module"])
MOBILE_DIR = Path(__file__).resolve().parents[1] / "mobile"
# ELIA98 reads the existing ELIA QUANT in-process read-only market cache.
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
        required_frames = ("M5", "M15", "H1", "H4", "D1")
        validation_pairs = {}
        for symbol in ("EURUSD", "GBPUSD"):
            frame_counts = {
                frame: len(pair_bars.get(symbol, {}).get(frame, []))
                if isinstance(pair_bars.get(symbol, {}).get(frame), list) else 0
                for frame in required_frames
            }
            quote_state = (quote_report.get(symbol) or {}).get("state", "UNAVAILABLE")
            missing = [frame for frame, count in frame_counts.items() if count < 60]
            validation_pairs[symbol] = {
                "quote_state": quote_state,
                "frame_counts": frame_counts,
                "minimum_closed_candles": 60,
                "missing_or_short_frames": missing,
                "ready": quote_state == "FRESH" and not missing,
            }
        candles_ready = all(
            validation_pairs[symbol]["missing_or_short_frames"] == []
            for symbol in ("EURUSD", "GBPUSD")
        )
        quotes_ready = all(
            validation_pairs[symbol]["quote_state"] == "FRESH"
            for symbol in ("EURUSD", "GBPUSD")
        )
        validation = {
            "required_frames": list(required_frames),
            "minimum_closed_candles_per_frame": 60,
            "pairs": validation_pairs,
            "state": "READY" if quotes_ready and candles_ready else "PARTIAL",
        }
        validation_reasons = []
        for symbol, item in validation_pairs.items():
            if item["quote_state"] != "FRESH":
                validation_reasons.append(f"{symbol}:QUOTE_{item['quote_state']}")
            for frame in item["missing_or_short_frames"]:
                validation_reasons.append(f"{symbol}:{frame}_CANDLES_{item['frame_counts'][frame]}_OF_60")
        normalized = {
            "provider": "ELIA_QUANT_SHARED_READ_ONLY",
            "snapshot_id": str(cache.get("updated_at_ms") or received),
            "received_at_ms": int(received),
            "quotes": pair_quotes,
            "bars": pair_bars,
            "dxy": source.get("dxy") if isinstance(source.get("dxy"), dict) else {},
            "news": source.get("news") if isinstance(source.get("news"), dict) else {},
            "data_valid": bool(quotes_ready and candles_ready),
            "data_validation": validation,
            "execution_enabled": False,
            "read_only": True,
        }
        status = {
            "state": "READY" if normalized["data_valid"] else "PARTIAL",
            "reason": None if normalized["data_valid"] else "; ".join(validation_reasons),
            "validation": validation,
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
            "validation": market.get("validation", {}),
            "reason": market.get("reason"),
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
        "candles": status.get("candles", {}),
        "validation": status.get("validation", {}),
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


@router.get("/elia98", include_in_schema=False, name="elia98_page")
def elia98_page():
    return FileResponse(MOBILE_DIR / "elia98.html")
