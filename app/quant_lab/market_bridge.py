"""Read-only market data bridge from ELIA TRADE into isolated ELIA QUANT.

Only HTTP GET requests are made to ELIA TRADE endpoints. No production writes,
credentials, broker routes, or order endpoints are used. Live top-of-book quotes
are independently validated against the same public BiQuote feed family used
as ELIA TRADE's keyless fallback because ELIA TRADE intentionally does not
expose raw bid/ask values on its public status endpoint.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
import os
import time

import httpx

SYMBOLS = ("EURUSD", "GBPUSD")
TIMEFRAMES = ("M5", "M15", "H1", "H4", "D1")
FRAME_MS = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000,
            "H4": 14_400_000, "D1": 86_400_000}


def _timestamp(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return None
        return int(dt.timestamp() * 1000)
    except ValueError:
        return None


def _get_json(client: httpx.Client, url: str, params: dict | None = None,
              extra_headers: dict[str, str] | None = None) -> dict:
    headers = {"Accept": "application/json", **(extra_headers or {})}
    response = client.get(url, params=params, headers=headers)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("provider returned a non-object JSON payload")
    return payload


def build_readonly_snapshot() -> dict[str, Any]:
    """Collect timestamped candles/context with read-only GET requests only."""
    base = os.environ.get("ELIA_TRADE_READONLY_BASE_URL", "").strip().rstrip("/")
    if not base:
        return {"state": "NOT_CONFIGURED",
                "reason": "ELIA_TRADE_READONLY_BASE_URL روی سرویس پژوهشی تنظیم نشده است."}
    if not base.startswith("https://"):
        return {"state": "INVALID_CONFIGURATION",
                "reason": "آدرس منبع ELIA TRADE باید HTTPS باشد."}

    readonly_token = os.environ.get("ELIA_QUANT_READONLY_TOKEN", "").strip()
    if not readonly_token:
        return {"state": "NOT_CONFIGURED",
                "reason": "توکن اختصاصی فقط‌خواندنی ELIA TRADE در ELIA QUANT تنظیم نشده است."}

    readonly_headers = {"X-Elia-Quant-Readonly": readonly_token}
    now_ms = int(time.time() * 1000)
    snapshot: dict[str, Any] = {
        "bars": {s: {tf: [] for tf in TIMEFRAMES} for s in SYMBOLS},
        "quotes": {},
        "dxy": {"status": "unknown", "trend": "UNKNOWN"},
        "news": {"status": "unknown", "events": []},
        "rate_differentials": {},
        "now_ms": now_ms,
        "source": "ELIA_TRADE_READ_ONLY_MIRROR",
    }
    report: dict[str, Any] = {
        "state": "PARTIAL", "source": base,
        "read_only": True, "write_requests": 0,
        "candles": {}, "quotes": {}, "context": {},
        "execution_enabled": False,
    }
    timeout = httpx.Timeout(12.0, connect=5.0)
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        # The existing ELIA TRADE endpoints are GET-only and return audited,
        # closed OHLC bars; each symbol/timeframe is handled independently.
        for symbol in SYMBOLS:
            report["candles"][symbol] = {}
            for timeframe in TIMEFRAMES:
                try:
                    data = _get_json(client, base + "/api/candles",
                                     {"symbol": symbol, "timeframe": timeframe, "limit": 300},
                                     extra_headers=readonly_headers)
                    rows = data.get("candles")
                    if data.get("valid") is True and isinstance(rows, list):
                        clean = []
                        duration = FRAME_MS[timeframe]
                        for row in rows:
                            if not isinstance(row, dict):
                                continue
                            try:
                                ts = int(row["ts"])
                                o, h, low, c = (float(row[k]) for k in
                                                ("open", "high", "low", "close"))
                            except (KeyError, TypeError, ValueError, OverflowError):
                                continue
                            if (ts > 0 and 0 < low <= min(o, c) <= max(o, c) <= h
                                    and ts + duration <= now_ms):
                                clean.append({"ts": ts, "open": o, "high": h,
                                              "low": low, "close": c, "complete": True})
                        clean.sort(key=lambda x: x["ts"])
                        # Do not synthesize missing frames or fill from another timeframe.
                        snapshot["bars"][symbol][timeframe] = clean[-300:]
                        report["candles"][symbol][timeframe] = {
                            "state": "READY" if clean else "EMPTY",
                            "count": len(clean), "source": data.get("source"),
                            "last_bar_ts": clean[-1]["ts"] if clean else None,
                        }
                    else:
                        report["candles"][symbol][timeframe] = {
                            "state": "UNAVAILABLE", "count": 0,
                            "reason": data.get("message", "منبع کندل معتبر در دسترس نیست")}
                except Exception as exc:
                    report["candles"][symbol][timeframe] = {
                        "state": "ERROR", "count": 0, "reason": type(exc).__name__}

        # ELIA TRADE's public status endpoint intentionally omits raw bid/ask.
        # Obtain a fresh, attributed top-of-book quote via its keyless BiQuote
        # fallback provider; reject stale, closed, or unattributed responses.
        for symbol in SYMBOLS:
            try:
                q = _get_json(client, f"https://biquote.io/api/{symbol}",
                              {"allowStale": "false"})
                ts = _timestamp(q.get("timestamp") or q.get("lastQuoteAt"))
                bid, ask = float(q.get("bid")), float(q.get("ask"))
                quote_now_ms = int(time.time() * 1000)
                if (ts is None or bid <= 0 or ask < bid or q.get("stale") is True
                        or q.get("marketState") != "open" or not 0 <= quote_now_ms-ts <= 90_000
                        or not str(q.get("source") or "").strip()):
                    raise ValueError("quote stale, closed, or unattributed")
                quote = {"bid": bid, "ask": ask, "ts": ts,
                         "source": "BiQuote:" + str(q["source"]),
                         "provider": "BiQuote", "market_state": "open",
                         "spread_pips": round((ask-bid)/0.0001, 3)}
                snapshot["quotes"][symbol] = quote
                report["quotes"][symbol] = {
                    "state": "FRESH", "age_ms": quote_now_ms-ts,
                    "spread_pips": quote["spread_pips"], "source": quote["source"]}
            except Exception as exc:
                report["quotes"][symbol] = {"state": "UNAVAILABLE",
                                            "reason": type(exc).__name__}

        # This GET refreshes the existing ELIA TRADE market-context cache; it
        # does not alter settings or execute any trading operation.
        try:
            context = _get_json(client, base + "/api/market-context",
                                extra_headers=readonly_headers)
            dxy = context.get("dxy")
            calendar = context.get("forex_calendar")
            if isinstance(dxy, dict):
                snapshot["dxy"] = dxy
            if isinstance(calendar, dict):
                normalized_news = dict(calendar)
                # The shared gate consumes the common normalized "clear" state.
                # BiQuote uses "available" for a complete, validated calendar.
                if (normalized_news.get("status") == "available"
                        and normalized_news.get("coverage_complete") is True
                        and normalized_news.get("truncated") is not True):
                    normalized_news["status"] = "clear"
                normalized_news.setdefault("checked_at", context.get("fetched_at", now_ms))
                normalized_news.setdefault("truncated", False)
                snapshot["news"] = normalized_news
            report["context"] = {
                "dxy": {"state": dxy.get("status", "unknown") if isinstance(dxy, dict) else "unknown",
                        "source": dxy.get("source") if isinstance(dxy, dict) else None,
                        "ts": dxy.get("ts") if isinstance(dxy, dict) else None},
                "news": {"state": calendar.get("status", "unknown") if isinstance(calendar, dict) else "unknown",
                         "source": calendar.get("source") if isinstance(calendar, dict) else None,
                         "event_count": len(calendar.get("events", [])) if isinstance(calendar, dict) and isinstance(calendar.get("events"), list) else 0,
                         "coverage_complete": bool(calendar.get("coverage_complete")) if isinstance(calendar, dict) else False},
            }
        except Exception as exc:
            report["context"] = {"state": "UNAVAILABLE", "reason": type(exc).__name__}

    candle_ready = sum(1 for sym in SYMBOLS for tf in TIMEFRAMES
                       if report["candles"].get(sym, {}).get(tf, {}).get("state") == "READY")
    quotes_ready = sum(1 for sym in SYMBOLS
                       if report["quotes"].get(sym, {}).get("state") == "FRESH")
    report["ready_timeframes"] = candle_ready
    report["total_timeframes"] = len(SYMBOLS) * len(TIMEFRAMES)
    report["fresh_quotes"] = quotes_ready
    report["state"] = "READY" if candle_ready == 10 and quotes_ready == 2 else "PARTIAL"
    snapshot["now_ms"] = int(time.time() * 1000)
    report["snapshot_created_at"] = snapshot["now_ms"]
    report["note"] = ("داده کندل از API فقط‌خواندنی ELIA TRADE؛ قیمت لحظه‌ای از BiQuote؛ "
                      "DXY و تقویم از زمینه بازار ELIA TRADE. داده ناقص به‌صورت مصنوعی تکمیل نمی‌شود.")
    return {"state": report["state"], "snapshot": snapshot, "report": report}
