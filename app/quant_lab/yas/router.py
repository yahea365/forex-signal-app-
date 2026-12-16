"""YAS page and read-only API for testing scalp/swing signals."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..shared_market_snapshot import _shared_quant_snapshot
from ..yk65.research_engines import _validated_bars
from .signal_engine import Mode, SignalEngine

router = APIRouter(tags=["YAS independent signal testing"])
MOBILE_DIR = Path(__file__).resolve().parents[1] / "mobile"
_ENGINES = {symbol: SignalEngine(symbol) for symbol in ("EURUSD", "GBPUSD")}
_FRAMES = {"SCALP": {"M5": 300_000, "H1": 3_600_000},
           "SWING": {"H4": 14_400_000}}


@router.get("/yas/index.html", include_in_schema=False, name="yas_page_bundle")
@router.get("/yas", include_in_schema=False, name="yas_page")
def yas_page():
    return FileResponse(MOBILE_DIR / "yas.html")


def _frame(snapshot: dict[str, Any], symbol: str, timeframe: str) -> pd.DataFrame:
    bars = _validated_bars(snapshot, symbol, timeframe)
    if not bars:
        raise HTTPException(status_code=503, detail=f"{symbol}_{timeframe}_CLOSED_BARS_NOT_READY")
    return pd.DataFrame(bars).assign(
        time=lambda df: pd.to_datetime(df["ts"], unit="ms", utc=True)
    ).set_index("time")[["open", "high", "low", "close"]]


def _ensure_fresh_closed_frame(frame: pd.DataFrame, timeframe: str,
                               received_at_ms: int) -> None:
    """Reject future or stale last-closed bars before calculating signals."""
    duration_ms = {"M5": 300_000, "H1": 3_600_000, "H4": 14_400_000}[timeframe]
    last_close_ms = int(frame.index[-1].timestamp() * 1000) + duration_ms
    age_ms = int(received_at_ms) - last_close_ms
    if age_ms < 0:
        raise HTTPException(status_code=409, detail=f"LATEST_{timeframe}_BAR_NOT_CONFIRMED_CLOSED")
    # Three bars of tolerance cover ordinary feed latency; a fresh quote is
    # independently required below, so stale weekend/session data cannot signal.
    if age_ms > 3 * duration_ms:
        raise HTTPException(status_code=409, detail=f"LATEST_{timeframe}_BAR_STALE")


@router.get("/api/yas/signals", name="yas_signal_test")
def yas_signal_test(symbol: str = "EURUSD", mode: str = "ALL") -> dict:
    symbol, mode = symbol.upper(), mode.upper()
    if symbol not in _ENGINES:
        raise HTTPException(status_code=422, detail="YAS_SUPPORTS_EURUSD_AND_GBPUSD_ONLY")
    if mode not in {"ALL", "SCALP", "SWING"}:
        raise HTTPException(status_code=422, detail="YAS_MODE_MUST_BE_ALL_SCALP_OR_SWING")

    snapshot, market = _shared_quant_snapshot()
    if not snapshot or snapshot.get("provider") != "ELIA_QUANT_SHARED_READ_ONLY":
        raise HTTPException(status_code=503, detail="SHARED_MARKET_DATA_NOT_READY")
    quote = (market.get("quotes") or {}).get(symbol) or {}
    if quote.get("state") != "FRESH":
        raise HTTPException(status_code=503, detail=f"{symbol}_FRESH_SHARED_QUOTE_NOT_READY")

    engine = _ENGINES[symbol]
    results = {}
    if mode in {"ALL", "SCALP"}:
        m5 = _frame(snapshot, symbol, "M5")
        h1 = _frame(snapshot, symbol, "H1")
        _ensure_fresh_closed_frame(m5, "M5", int(snapshot["received_at_ms"]))
        _ensure_fresh_closed_frame(h1, "H1", int(snapshot["received_at_ms"]))
        results["scalp"] = engine.scalp_signal(m5, h1).to_dict()
    if mode in {"ALL", "SWING"}:
        h4 = _frame(snapshot, symbol, "H4")
        _ensure_fresh_closed_frame(h4, "H4", int(snapshot["received_at_ms"]))
        results["swing"] = engine.swing_signal(h4).to_dict()

    return {
        "module": "YAS", "symbol": symbol, "mode": mode,
        "state": "RESEARCH_ONLY", "signals": results,
        "market_data": {
            "provider": "ELIA_QUANT_SHARED_READ_ONLY",
            "snapshot_id": snapshot.get("snapshot_id"),
            "read_only": True,
        },
        "scientific_status": "NOT_VALIDATED",
        "score_is_probability": False,
        "execution_enabled": False,
        "can_modify_elia_quant_signals": False,
    }
