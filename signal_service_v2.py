"""Parallel v3 signal scan; preserves the v1/v2 scan unchanged."""
from __future__ import annotations
from typing import Any
import time

from signal_engine_v3 import analyze
from signal_service_v1 import _prepare_payload, _wait, SUPPORTED, MODES


def analyze_one_v3(symbol: str, mode: str, snapshot: dict[str, Any], now_ms: int):
    payload, rejected = _prepare_payload(symbol, mode, snapshot, now_ms)
    if rejected:
        return rejected | {"strategy_version": "signal-engine-v3.0-experimental", "comparison_status": "V3_WAIT"}
    result = analyze(payload)
    result["data_sources"] = {
        "quote": snapshot["quotes"][symbol]["source"],
        "dxy": snapshot["dxy"]["source"],
        "news": snapshot["news"]["source"],
    }
    result["disclaimer"] = "موتور ۳ آزمایشی است؛ امتیاز فنی احتمال برد نیست و هیچ سفارشی ارسال نمی‌کند."
    result["execution_enabled"] = False
    return result


def scan_v3(snapshot: dict[str, Any], now_ms: int | None = None) -> dict[str, Any]:
    now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    results = {}
    for symbol in SUPPORTED:
        results[symbol] = {}
        for mode in MODES:
            results[symbol][mode] = analyze_one_v3(symbol, mode, snapshot, now_ms)
    signals = sum(1 for modes in results.values() for item in modes.values() if item.get("status") == "SIGNAL")
    return {
        "generated_at_ms": now_ms,
        "strategy_version": "signal-engine-v3.0-experimental",
        "execution_enabled": False,
        "symbols": results,
        "summary": {"signals": signals, "waiting": 4-signals},
        "disclaimer": "نسخه آزمایشی برای مقایسه هم‌زمان با موتور قبلی؛ بدون اجرای سفارش.",
    }
