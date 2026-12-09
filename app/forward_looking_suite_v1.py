"""Forward-looking eight-core diagnostic suite; advisory only, no order execution."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any
import time

try:
    from forward_math_candle_engine_v1 import analyze_forward_math_candles, forecast_first_passage
    from market_context_v1 import market_structure, false_breakout
    from market_context_gate_v1 import validate_dxy_context, evaluate_news_context
    from probabilistic_forecast_v1 import forecast_snapshot
    from elia_predictive_ai_v1 import predictive_ai_snapshot
except ImportError:
    from .forward_math_candle_engine_v1 import analyze_forward_math_candles, forecast_first_passage
    from ..market_context_v1 import market_structure, false_breakout
    from ..market_context_gate_v1 import validate_dxy_context, evaluate_news_context
    from .probabilistic_forecast_v1 import forecast_snapshot
    from .elia_predictive_ai_v1 import predictive_ai_snapshot

SYMBOLS = ("EURUSD", "GBPUSD")
TIMEFRAMES = ("M1", "M5", "M15", "H1", "H4", "D1")


def _bars(snapshot: dict, symbol: str, tf: str) -> list[dict]:
    raw = (((snapshot.get("bars") or {}).get(symbol) or {}).get(tf) or [])
    rows = []
    for item in raw:
        if not isinstance(item, dict) or item.get("complete") is False:
            continue
        try:
            ts = int(item.get("ts", item.get("timestamp")))
            o, h, lo, c = (float(item[k]) for k in ("open", "high", "low", "close"))
            if ts > 0 and min(o, h, lo, c) > 0 and h >= max(o, lo, c) and lo <= min(o, h, c):
                rows.append({"ts": ts, "open": o, "high": h, "low": lo, "close": c})
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return sorted({r["ts"]: r for r in rows}.values(), key=lambda x: x["ts"])


def _continuity(rows: list[dict], tf: str, now_ms: int) -> dict:
    minutes = {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240, "D1": 1440}.get(tf)
    if not rows or not minutes:
        return {"state": "PARTIAL", "reason": "NO_VALID_CLOSED_CANDLES", "count": len(rows)}
    gaps = 0
    for a, b in zip(rows, rows[1:]):
        delta = b["ts"] - a["ts"]
        expected = minutes * 60_000
        # FX weekend closure is expected; all other missing intervals remain visible.
        if delta > expected * 1.8:
            ad = datetime.fromtimestamp(a["ts"] / 1000, tz=timezone.utc)
            bd = datetime.fromtimestamp(b["ts"] / 1000, tz=timezone.utc)
            weekend = ad.weekday() == 4 and bd.weekday() == 6 and delta <= 72 * 3600_000
            if not weekend:
                gaps += 1
    age = max(0, now_ms - (rows[-1]["ts"] + minutes * 60_000))
    fresh_limit = max(minutes * 60_000 * 3, 120_000)
    return {"state": "READY" if gaps == 0 and age <= fresh_limit else "PARTIAL",
            "count": len(rows), "gaps": gaps, "age_ms": age,
            "reason": None if gaps == 0 and age <= fresh_limit else "GAP_OR_STALE_CANDLE_DATA"}


def _as_objects(rows: list[dict]):
    return [SimpleNamespace(open=x["open"], high=x["high"], low=x["low"], close=x["close"])
            for x in rows]


def build_forward_looking_suite(snapshot: Any, latest_scan: Any = None, now_ms: int | None = None) -> dict:
    now_ms = int(now_ms or time.time() * 1000)
    if not isinstance(snapshot, dict):
        return {"state": "WAIT", "reason": "NO_MARKET_SNAPSHOT", "symbols": {},
                "execution_enabled": False}
    try:
        stats = forecast_snapshot(snapshot)
    except Exception as exc:
        stats = {"state": "WAIT", "error": type(exc).__name__, "symbols": {}}
    try:
        ai = predictive_ai_snapshot(snapshot)
    except Exception as exc:
        ai = {"state": "SILENCE", "error": type(exc).__name__, "symbols": {}}

    dxy_ok, dxy_reason = validate_dxy_context(snapshot.get("dxy") or {}, now_ms)
    news_root = snapshot.get("news") or {}
    output = {}
    scan_symbols = (latest_scan or {}).get("symbols", {}) if isinstance(latest_scan, dict) else {}
    for symbol in SYMBOLS:
        by_tf = {tf: _bars(snapshot, symbol, tf) for tf in TIMEFRAMES}
        quality = {tf: _continuity(by_tf[tf], tf, now_ms) for tf in ("M5", "M15", "H1", "H4", "D1")}
        m15 = by_tf["M15"]
        m5 = by_tf["M5"]
        structure = (market_structure(m15, lookback=min(120, len(m15)))
                     if len(m15) >= 40 else {"state": "UNKNOWN", "reason": "INSUFFICIENT_M15_BARS"})
        candle_rows = _as_objects(m15)
        candle = analyze_forward_math_candles(candle_rows) if len(candle_rows) >= 30 else {
            "state": "UNKNOWN", "reason": "INSUFFICIENT_M15_BARS", "watch": False,
            "confirmed": False, "trade_signal": False}
        pullback_rows = _as_objects(m5 if len(m5) >= 30 else m15)
        pullback = analyze_forward_math_candles(pullback_rows) if len(pullback_rows) >= 30 else {
            "state": "UNKNOWN", "reason": "INSUFFICIENT_M5_M15_BARS", "watch": False,
            "confirmed": False, "trade_signal": False}
        false_break = false_breakout(m15) if len(m15) >= 21 else {"detected": False, "direction": None}
        passage = forecast_first_passage(candle_rows, horizons=(2, 6, 16, 96), simulations=700) if len(candle_rows) >= 80 else {
            "state": "UNKNOWN", "reason": "INSUFFICIENT_M15_HISTORY", "probability_claim": False,
            "trade_signal": False, "horizons": {}}
        news_ok, news_reason, news_state = evaluate_news_context(news_root, symbol, now_ms)
        stats_item = (stats.get("symbols") or {}).get(symbol, {})
        ai_item = (ai.get("symbols") or {}).get(symbol, {})
        scan_item = scan_symbols.get(symbol, {}) if isinstance(scan_symbols, dict) else {}
        signals = scan_item.get("signals") or []
        diagnostics = scan_item.get("engine_diagnostics") or {}
        def setup_core(name):
            active = [s for s in signals if str(s.get("engine", "")).upper() == name]
            diag = diagnostics.get(name, {})
            return {"status": "SIGNAL" if active else str(diag.get("status", "WAIT")).upper(),
                    "signals": active, "reasons": diag.get("reasons", [])}
        output[symbol] = {
            "as_of_ms": now_ms, "data_quality": quality,
            "cores": [
                {"id": 1, "name": "MARKET_STRUCTURE", "status": "READY" if structure.get("state") != "UNKNOWN" else "WAIT", "result": structure},
                {"id": 2, "name": "CANDLE_BEHAVIOR", "status": candle.get("state", "UNKNOWN"), "result": candle},
                {"id": 3, "name": "EARLY_PULLBACK_REVERSAL", "status": pullback.get("state", "UNKNOWN"), "result": pullback},
                {"id": 4, "name": "SCALP_M1_M5", **setup_core("SCALP")},
                {"id": 5, "name": "SWING_M15_H1_H4_D1", **setup_core("SWING")},
                {"id": 6, "name": "PROBABILISTIC_FORECAST", "status": stats_item.get("state", "WAIT"), "result": stats_item,
                 "monte_carlo_first_passage": passage},
                {"id": 7, "name": "DXY_INTERMARKET", "status": "READY" if dxy_ok else "PARTIAL", "result": snapshot.get("dxy") or {}, "reason": dxy_reason},
                {"id": 8, "name": "ECONOMIC_NEWS", "status": "READY" if news_ok else "PARTIAL", "result": news_state, "reason": news_reason},
            ],
            "predictive_ai_research": ai_item,
            "false_breakout": false_break,
            "decision_policy": {
                "final_signal_override": False, "research_forecasts_vote": False,
                "dxy_news_vote": False, "execution_enabled": False,
                "note": "این خروجی تشخیصی/پژوهشی است؛ تا اعتبارسنجی خارج‌ازنمونه، هسته‌های پژوهشی سیگنال تولیدی را تغییر نمی‌دهند."
            }
        }
    return {"version": "elia-forward-suite-v1.0", "state": "AVAILABLE",
            "symbols": output, "execution_enabled": False,
            "probabilities_calibrated": False,
            "note": "سناریوهای Monte Carlo و مدل‌های پژوهشی خام‌اند؛ احتمال کالیبره یا تضمین موفقیت نیستند."}
