#!/usr/bin/env python3
"""Strict market-snapshot gateway for the conservative FX signal engines.

This is an offline/backend integration layer only. It does not fetch prices,
news or DXY and never places orders. Missing, stale or unattributed external
context is converted to WAIT before the strategy engine is called.
"""
from __future__ import annotations
from typing import Any
import time
import math
import os
import signal_engine_v2
from market_context_gate_v1 import validate_dxy_context, evaluate_news_context
from app.quant_lab.tp_sl_pivot_overlay import calculate_levels

MAX_QUOTE_AGE_MS = 30_000
MAX_DXY_AGE_MS = 60 * 60_000
MAX_NEWS_CHECK_AGE_MS = 5 * 60_000
SUPPORTED = ("EURUSD", "GBPUSD")
MODES = ("SCALP", "SWING")
PIP = {"EURUSD": 0.0001, "GBPUSD": 0.0001}
SPREAD_CAP_PIPS = {"EURUSD": 0.8, "GBPUSD": 1.2}
# Reversible research flag. OFF by default until the paired Bid/Ask OOS
# comparison is reviewed. This flag only replaces levels on existing SIGNALs.
TP_SL_PIVOT_OVERLAY_ENABLED = os.getenv("ELIA_TP_SL_PIVOT_OVERLAY", "0").strip() == "1"
TP_SL_OVERLAY_COMMISSION_PIPS = float(os.getenv("ELIA_TP_SL_COMMISSION_PIPS", "0"))
TP_SL_OVERLAY_SLIPPAGE_PIPS = float(os.getenv("ELIA_TP_SL_SLIPPAGE_PIPS", "0"))


def _wait(reason: str) -> dict[str, Any]:
    return {"status": "WAIT", "message": "فعلاً وارد معامله نشو", "reason": reason}


def _fresh_timestamp(value: Any, now_ms: int, max_age_ms: int) -> bool:
    return (isinstance(value, int) and not isinstance(value, bool)
            and 0 <= now_ms - value <= max_age_ms)


def _prepare_payload(symbol: str, mode: str, snapshot: dict[str, Any], now_ms: int):
    if symbol not in SUPPORTED:
        return None, _wait("نماد پشتیبانی نمی‌شود")
    quote = snapshot.get("quotes", {}).get(symbol)
    if not isinstance(quote, dict):
        return None, _wait("قیمت زنده Bid/Ask دریافت نشده است")
    if not _fresh_timestamp(quote.get("ts"), now_ms, MAX_QUOTE_AGE_MS):
        return None, _wait("زمان قیمت زنده معتبر یا تازه نیست")
    if not isinstance(quote.get("source"), str) or not quote["source"].strip():
        return None, _wait("منبع قیمت زنده مشخص نیست")
    try:
        bid, ask = float(quote["bid"]), float(quote["ask"])
        if not (math.isfinite(bid) and math.isfinite(ask)) or bid <= 0 or ask < bid:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return None, _wait("مقادیر Bid/Ask نامعتبر هستند")
    spread_pips = (ask - bid) / PIP[symbol]
    if spread_pips > SPREAD_CAP_PIPS[symbol]:
        return None, _wait(f"اسپرد {spread_pips:.2f} پیپ؛ بالاتر از سقف محافظه‌کارانه")

    dxy = snapshot.get("dxy")
    dxy_ok, dxy_reason = validate_dxy_context(dxy, now_ms)
    if not dxy_ok:
        return None, _wait(dxy_reason)

    news = snapshot.get("news")
    news_ok, news_reason, news_state = evaluate_news_context(news, symbol, now_ms)
    if not news_ok:
        return None, _wait(news_reason)

    bars_by_symbol = snapshot.get("bars", {}).get(symbol)
    if not isinstance(bars_by_symbol, dict):
        return None, _wait("داده کندل‌های نماد موجود نیست")
    payload = {
        "symbol": symbol,
        "mode": mode,
        "now_ms": now_ms,
        "quote": {k: quote.get(k) for k in ("bid", "ask", "ts")},
        "news_status": news_state["status"],
        "dxy_trend": dxy["trend"],
        "bars": bars_by_symbol,
    }
    return payload, None


def analyze_one(symbol: str, mode: str, snapshot: dict[str, Any], now_ms: int | None = None):
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    if mode not in MODES:
        return _wait("حالت تحلیل نامعتبر است")
    if not isinstance(snapshot, dict):
        return _wait("ساختار داده بازار معتبر نیست")
    payload, rejected = _prepare_payload(symbol, mode, snapshot, now_ms)
    if rejected:
        return rejected
    result = signal_engine_v2.analyze(payload)
    # Isolated post-processing: only price levels of an already-created SIGNAL
    # may change. Signal generation, status, side, entry and IDs are untouched.
    if TP_SL_PIVOT_OVERLAY_ENABLED and result.get("status") == "SIGNAL":
        timeframe = "M15" if mode == "SCALP" else "H1"
        bars = payload.get("bars", {}).get(timeframe)
        quote = snapshot["quotes"][symbol]
        spread_pips = (float(quote["ask"]) - float(quote["bid"])) / PIP[symbol]
        result = calculate_levels(
            result, bars, symbol=symbol, mode=mode, spread_pips=spread_pips,
            commission_pips=TP_SL_OVERLAY_COMMISSION_PIPS,
            slippage_pips=TP_SL_OVERLAY_SLIPPAGE_PIPS, pip_size=PIP[symbol])
    else:
        result["tp_sl_overlay"] = {
            "status": "DISABLED",
            "version": "pivot-pullback-cost-v1",
            "feature_flag": "ELIA_TP_SL_PIVOT_OVERLAY",
            "original_levels_preserved": True,
        }
    result["data_sources"] = {
        "quote": snapshot["quotes"][symbol]["source"],
        "dxy": snapshot["dxy"]["source"],
        "news": snapshot["news"]["source"],
    }
    result["disclaimer"] = "امتیاز فنی، احتمال آماری برد نیست؛ این خروجی توصیه تضمین‌شده یا سفارش معاملاتی نیست."
    return result


def scan(snapshot: dict[str, Any], now_ms: int | None = None) -> dict[str, Any]:
    """Return all four independent symbol/mode evaluations in a stable schema."""
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    results = {}
    for symbol in SUPPORTED:
        results[symbol] = {}
        for mode in MODES:
            results[symbol][mode] = analyze_one(symbol, mode, snapshot, now_ms)
    return {
        "generated_at_ms": now_ms,
        "execution_enabled": False,
        "symbols": results,
        "summary": {
            "signals": sum(1 for s in results.values() for r in s.values() if r.get("status") == "SIGNAL"),
            "waiting": sum(1 for s in results.values() for r in s.values() if r.get("status") == "WAIT"),
        },
    }


if __name__ == "__main__":
    import json, sys
    data = json.load(sys.stdin)
    print(json.dumps(scan(data), ensure_ascii=False, indent=2))
