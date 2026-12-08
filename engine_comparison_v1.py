"""Research-only side-by-side adapter for the three FX signal engines.

This module does not fetch data, bypass the existing quote/news/DXY gates, or
place orders. V1/V2 use their existing strict service preparation; ELIA V3
receives only validated, explicitly closed candles.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import signal_engine_v1
import signal_engine_v2
from signal_service_v1 import _prepare_payload
from app.predictive_engine_v3 import elia_predictive_engine_v3

SYMBOLS = ("EURUSD", "GBPUSD")
TIMEFRAMES = ("M5", "M15", "H1", "H4", "D1")
BADGES = {
    "ENGINE_V1": {"source_label": "Engine 1", "source_badge": "V1", "source_color": "#A78BFA"},
    "ENGINE_V2": {"source_label": "Engine 2", "source_badge": "V2", "source_color": "#38C98B"},
    "ELIA_V3": {"source_label": "Elia", "source_badge": "ELIA", "source_color": "#168BFF"},
}


def _wait(reason: str, engine: str) -> dict[str, Any]:
    return {
        "status": "WAIT",
        "side": "WAIT",
        "is_entry_signal": False,
        "live_entry_authorized": False,
        "reason": reason,
        "engine": engine,
        **BADGES[engine],
    }


def _closed_frames(symbol_bars: Any, now_ms: int) -> tuple[dict[str, list], dict[str, str]]:
    if not isinstance(symbol_bars, dict):
        return {}, {tf: "ساختار کندل‌ها موجود نیست" for tf in TIMEFRAMES}
    valid: dict[str, list] = {}
    errors: dict[str, str] = {}
    for tf in TIMEFRAMES:
        raw = symbol_bars.get(tf)
        if raw is None:
            continue
        try:
            valid[tf] = signal_engine_v1.validate_bars(raw, tf, now_ms)
        except (signal_engine_v1.DataError, TypeError, ValueError) as exc:
            errors[tf] = str(exc)
    return valid, errors


def _v3_result(frames: dict[str, list], quote: Any, now_ms: int) -> dict[str, Any]:
    if not isinstance(quote, dict):
        return {"scalp": _wait("قیمت زنده برای کنترل هزینه در دسترس نیست", "ELIA_V3"),
                "swing": _wait("قیمت زنده برای کنترل هزینه در دسترس نیست", "ELIA_V3"),
                "multi_day": _wait("داده چندروزه موجود نیست", "ELIA_V3")}
    try:
        bid, ask = float(quote["bid"]), float(quote["ask"])
        qts = quote["ts"]
        source = quote.get("source")
        if (not isinstance(qts, int) or isinstance(qts, bool)
                or qts > now_ms or now_ms - qts > 30_000
                or not isinstance(source, str) or not source.strip()
                or bid <= 0 or ask < bid):
            raise ValueError("invalid or stale quote")
        spread = ask - bid
    except (KeyError, TypeError, ValueError):
        return {"scalp": _wait("قیمت Bid/Ask نامعتبر است", "ELIA_V3"),
                "swing": _wait("قیمت Bid/Ask نامعتبر است", "ELIA_V3"),
                "multi_day": _wait("قیمت Bid/Ask نامعتبر است", "ELIA_V3")}

    # The V3 feature API consumes OHLC objects; this adapter supplies only
    # closed rows returned by the strict timestamp/completeness validator.
    object_frames = {
        tf: [SimpleNamespace(open=x["open"], high=x["high"], low=x["low"], close=x["close"])
             for x in rows]
        for tf, rows in frames.items()
    }
    spreads = {"M5": spread, "M15": spread, "H1": spread}
    result = elia_predictive_engine_v3(object_frames, spreads)
    result["safety"] = {
        "research_only": True,
        "live_entry_authorized": False,
        "trade_execution": False,
        "closed_candles_only": True,
        "missing_external_context": ["DXY", "NEWS"],
    }
    for key in ("scalp", "swing", "multi_day"):
        result[key]["engine"] = "ELIA_V3"
        result[key]["live_entry_authorized"] = False
        result[key]["warnings"] = list(result[key].get("reasons", [])) + [
            "خروجی پژوهشی است؛ تا اعتبارسنجی مستقل، سیگنال ورود زنده محسوب نمی‌شود."
        ]
    return result


def compare_snapshot(snapshot: dict[str, Any], now_ms: int) -> dict[str, Any]:
    """Evaluate V1, V2 and ELIA V3 independently on the same market snapshot."""
    if not isinstance(snapshot, dict) or not isinstance(now_ms, int) or isinstance(now_ms, bool):
        return {"ok": False, "reason": "ساختار snapshot یا زمان مرجع نامعتبر است", "symbols": {}}

    output: dict[str, Any] = {}
    for symbol in SYMBOLS:
        output[symbol] = {"SCALP": {}, "SWING": {}, "MULTI_DAY": {}}
        quote = snapshot.get("quotes", {}).get(symbol) if isinstance(snapshot.get("quotes"), dict) else None
        symbol_bars = snapshot.get("bars", {}).get(symbol) if isinstance(snapshot.get("bars"), dict) else None
        frames, frame_errors = _closed_frames(symbol_bars, now_ms)

        for mode in ("SCALP", "SWING"):
            payload, rejected = _prepare_payload(symbol, mode, snapshot, now_ms)
            if rejected:
                v1 = _wait(rejected.get("reason", "داده یا زمینه بیرونی معتبر نیست"), "ENGINE_V1")
                v2 = _wait(rejected.get("reason", "داده یا زمینه بیرونی معتبر نیست"), "ENGINE_V2")
            else:
                try:
                    v1 = signal_engine_v1.analyze(payload)
                    v2 = signal_engine_v2.analyze(payload)
                except Exception as exc:
                    v1 = _wait(f"خطای ایمن در ارزیابی ({type(exc).__name__})", "ENGINE_V1")
                    v2 = _wait(f"خطای ایمن در ارزیابی ({type(exc).__name__})", "ENGINE_V2")
                v1.update({"engine": "ENGINE_V1", **BADGES["ENGINE_V1"], "is_entry_signal": v1.get("status") == "SIGNAL"})
                v2.update({"engine": "ENGINE_V2", **BADGES["ENGINE_V2"], "is_entry_signal": v2.get("status") == "SIGNAL"})
            output[symbol][mode]["ENGINE_V1"] = v1
            output[symbol][mode]["ENGINE_V2"] = v2

        v3 = _v3_result(frames, quote, now_ms)
        output[symbol]["SCALP"]["ELIA_V3"] = v3["scalp"]
        output[symbol]["SWING"]["ELIA_V3"] = v3["swing"]
        output[symbol]["MULTI_DAY"]["ELIA_V3"] = v3["multi_day"]
        output[symbol]["ELIA_V3_DATA_DIAGNOSTICS"] = {
            "validated_timeframes": sorted(frames),
            "rejected_timeframes": frame_errors,
        }

    return {
        "ok": True,
        "generated_at_ms": now_ms,
        "comparison_only": True,
        "execution_enabled": False,
        "engines": ["ENGINE_V1", "ENGINE_V2", "ELIA_V3"],
        "symbols": output,
        "notice": "V3 خروجی پژوهشی است و به‌عنوان ورود زنده مجاز نیست؛ V1/V2 نیز تابع تمام گیت‌های فعلی داده، خبر و DXY هستند.",
    }
