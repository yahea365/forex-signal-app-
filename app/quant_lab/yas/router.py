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
        for tf, frame in (("M5", 300_000), ("H1", 3_600_000)):
            last_close_ms = int((m5 if tf == "M5" else h1).index[-1].timestamp() * 1000) + frame
            if last_close_ms > int(snapshot["received_at_ms"]):
                raise HTTPException(status_code=409, detail=f"LATEST_{tf}_BAR_NOT_CONFIRMED_CLOSED")
        results["scalp"] = engine.scalp_signal(m5, h1).to_dict()
    if mode in {"ALL", "SWING"}:
        h4 = _frame(snapshot, symbol, "H4")
        last_close_ms = int(h4.index[-1].timestamp() * 1000) + 14_400_000
        if last_close_ms > int(snapshot["received_at_ms"]):
            raise HTTPException(status_code=409, detail="LATEST_H4_BAR_NOT_CONFIRMED_CLOSED")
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


_FRAME_MS = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000,
             "H4": 14_400_000, "D1": 86_400_000}


@router.get("/api/yas/bars", name="yas_chart_bars")
def yas_chart_bars(symbol: str = "EURUSD", timeframe: str = "M5",
                   limit: int = 240) -> dict:
    """Return only validated, fully closed OHLC bars from the shared read-only snapshot."""
    symbol, timeframe = symbol.upper(), timeframe.upper()
    if symbol not in _ENGINES:
        raise HTTPException(status_code=422, detail="YAS_SUPPORTS_EURUSD_AND_GBPUSD_ONLY")
    if timeframe not in _FRAME_MS:
        raise HTTPException(status_code=422, detail="YAS_TIMEFRAME_MUST_BE_M5_M15_H1_H4_OR_D1")
    limit = max(60, min(int(limit), 500))

    snapshot, _market = _shared_quant_snapshot()
    if not snapshot or snapshot.get("provider") != "ELIA_QUANT_SHARED_READ_ONLY":
        raise HTTPException(status_code=503, detail="SHARED_MARKET_DATA_NOT_READY")
    rows = _validated_bars(snapshot, symbol, timeframe)
    if not rows:
        raise HTTPException(status_code=503, detail=f"{symbol}_{timeframe}_CLOSED_BARS_NOT_READY")

    received_at = int(snapshot.get("received_at_ms") or 0)
    frame_ms = _FRAME_MS[timeframe]
    closed = [row for row in rows
              if int(row["ts"]) + frame_ms <= received_at]
    if len(closed) < 2:
        raise HTTPException(status_code=503, detail=f"{symbol}_{timeframe}_TWO_CLOSED_BARS_REQUIRED")

    return {
        "module": "YAS", "symbol": symbol, "timeframe": timeframe,
        "bars": closed[-limit:],
        "count": min(len(closed), limit),
        "snapshot_id": snapshot.get("snapshot_id"),
        "provider": "ELIA_QUANT_SHARED_READ_ONLY",
        "read_only": True,
        "closed_bars_only": True,
        "execution_enabled": False,
    }
