"""Fail-closed RealMarketAPI DXY H1 history client.

This is a provisional provider integration. It requires REALMARKETAPI_KEY and
never fabricates a DXY value. The provider documents DXY on Starter+ and H1
historical candles. API authentication is a query parameter per provider docs;
requests and exceptions are deliberately not logged to avoid credential leaks.
"""
from __future__ import annotations

import math
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

BASE_URL = "https://api.realmarketapi.com/api/v1/history"
SOURCE = "RealMarketAPI:DXY"
TIMEFRAME = "H1"
CACHE_TTL_MS = 5 * 60_000
MIN_REQUEST_INTERVAL_MS = 5 * 60_000
REQUEST_TIMEOUT_SECONDS = 10.0
HISTORY_LOOKBACK_HOURS = 72
MIN_CLOSED_BARS = 22
MAX_BAR_GAP_MS = 4 * 60 * 60_000
MAX_CLOSED_BAR_AGE_MS = 60 * 60_000


class DxyProviderError(RuntimeError):
    """Safe provider error; must not include URL/query/API key."""


def _parse_utc_ms(value: Any) -> int | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return int(parsed.astimezone(timezone.utc).timestamp() * 1000)


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _ema(values: list[float], period: int) -> list[float]:
    if len(values) < period:
        return []
    alpha = 2.0 / (period + 1)
    seed = sum(values[:period]) / period
    out = [seed]
    current = seed
    for value in values[period:]:
        current = alpha * value + (1.0 - alpha) * current
        out.append(current)
    return out


def normalize_dxy_history(payload: Any, *, now_ms: int) -> dict[str, Any]:
    """Normalize documented /history OHLCV rows into strict H1 DXY context."""
    unknown = {
        "status": "unknown", "trend": "UNKNOWN", "value": None,
        "timeframe": TIMEFRAME, "method": "EMA9/EMA21 + EMA21 slope on closed H1 bars",
        "ts": None, "source": SOURCE, "reason": "داده معتبر DXY دریافت نشد",
    }
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        unknown["reason"] = "ساختار تاریخچه DXY نامعتبر است"
        return unknown

    rows: list[tuple[int, float, float, float, float]] = []
    for raw in payload["data"]:
        if not isinstance(raw, dict):
            unknown["reason"] = "ساختار یکی از کندل‌های DXY نامعتبر است"
            return unknown
        if raw.get("symbolCode") not in (None, "DXY"):
            unknown["reason"] = "نماد پاسخ با DXY مطابقت ندارد"
            return unknown
        open_ms = _parse_utc_ms(raw.get("openTime"))
        op = _finite_number(raw.get("openPrice"))
        hi = _finite_number(raw.get("highPrice"))
        lo = _finite_number(raw.get("lowPrice"))
        cl = _finite_number(raw.get("closePrice"))
        if open_ms is None or None in (op, hi, lo, cl):
            unknown["reason"] = "زمان یا OHLC یکی از کندل‌های DXY نامعتبر است"
            return unknown
        if open_ms > now_ms + 5 * 60_000:
            unknown["reason"] = "زمان کندل DXY در آینده قرار دارد"
            return unknown
        if min(op, hi, lo, cl) <= 0 or hi < max(op, cl, lo) or lo > min(op, cl, hi):
            unknown["reason"] = "رابطه OHLC کندل DXY ناسازگار است"
            return unknown
        close_ms = open_ms + 60 * 60_000
        # Ignore an in-progress candle; never treat it as a completed H1 bar.
        if close_ms <= now_ms:
            rows.append((open_ms, op, hi, lo, cl))

    if len(rows) < MIN_CLOSED_BARS:
        unknown["reason"] = "برای محاسبه روند DXY حداقل ۲۲ کندل بسته H1 لازم است"
        return unknown
    rows.sort(key=lambda row: row[0])
    times = [row[0] for row in rows]
    if len(times) != len(set(times)):
        unknown["reason"] = "کندل‌های تکراری DXY شناسایی شدند"
        return unknown
    if any(b <= a for a, b in zip(times, times[1:])):
        unknown["reason"] = "ترتیب زمانی کندل‌های DXY نامعتبر است"
        return unknown
    if any(b - a > MAX_BAR_GAP_MS for a, b in zip(times, times[1:])):
        unknown["reason"] = "در تاریخچه DXY فاصله زمانی غیرمجاز وجود دارد"
        return unknown

    latest_open, _, _, _, latest_close = rows[-1]
    latest_close_ts = latest_open + 60 * 60_000
    age = now_ms - latest_close_ts
    if age < 0 or age > MAX_CLOSED_BAR_AGE_MS:
        unknown["reason"] = "آخرین کندل بسته DXY قدیمی یا زمان آن نامعتبر است"
        return unknown

    closes = [row[4] for row in rows]
    ema9 = _ema(closes, 9)
    ema21 = _ema(closes, 21)
    if not ema9 or not ema21 or len(ema21) < 3:
        unknown["reason"] = "تاریخچه برای محاسبه EMA روند DXY کافی نیست"
        return unknown
    # Align EMA9 to the end of the series; both arrays are seeded at different offsets.
    ema9_now = ema9[-1]
    ema21_now = ema21[-1]
    ema21_prev3 = ema21[-3]
    slope_up = ema21_now > ema21_prev3
    slope_down = ema21_now < ema21_prev3
    if ema9_now > ema21_now and slope_up:
        trend = "BUY"
    elif ema9_now < ema21_now and slope_down:
        trend = "SELL"
    else:
        trend = "NEUTRAL"

    return {
        "status": "valid", "trend": trend, "value": latest_close,
        "timeframe": TIMEFRAME,
        "method": "EMA9/EMA21 + EMA21 slope over 3 closed H1 observations",
        "ts": latest_close_ts, "source": SOURCE,
        "candles": [{"ts": row[0] + 60 * 60_000, "open": row[1], "high": row[2], "low": row[3], "close": row[4]} for row in rows[-72:]],
        "provider_open_time": datetime.fromtimestamp(latest_open / 1000, tz=timezone.utc).isoformat(),
        "checked_at": now_ms, "age_ms": age, "closed_bars": len(rows),
        "reason": "تاریخچه بسته H1 شاخص دلار معتبر است",
    }


class RealMarketDxyClient:
    def __init__(self, *, api_key: str | None = None, http_client: Any | None = None,
                 timeout_seconds: float = REQUEST_TIMEOUT_SECONDS,
                 cache_ttl_ms: int = CACHE_TTL_MS) -> None:
        self._api_key = (api_key if api_key is not None else os.getenv("REALMARKETAPI_KEY", "")).strip()
        self._http = http_client or httpx.Client(timeout=timeout_seconds)
        self._owns_http = http_client is None
        self._timeout = timeout_seconds
        self._cache_ttl_ms = max(60_000, int(cache_ttl_ms))
        self._lock = threading.RLock()
        self._cached: dict[str, Any] | None = None
        self._cached_at_ms: int | None = None
        self._last_attempt_ms: int | None = None
        self._retry_after_ms: int | None = None
        self._last_status = "not_started"
        self._last_error: str | None = None

    def fetch(self, *, now_ms: int | None = None, force_refresh: bool = False) -> dict[str, Any]:
        now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
        if not self._api_key:
            self._last_status = "missing_api_key"
            return normalize_dxy_history(None, now_ms=now_ms) | {"reason": "کلید RealMarketAPI تنظیم نشده است"}
        with self._lock:
            if (self._cached is not None and self._cached_at_ms is not None
                    and 0 <= now_ms - self._cached_at_ms < self._cache_ttl_ms and not force_refresh):
                normalized = dict(self._cached)
                normalized["checked_at"] = now_ms
                normalized["cache_hit"] = True
                self._last_status = "cache_hit"
                return normalized
            if self._retry_after_ms is not None and now_ms < self._retry_after_ms and not force_refresh:
                self._last_status = "cooldown"
                return normalize_dxy_history(None, now_ms=now_ms) | {"reason": "سرویس DXY در دوره انتظار پس از خطا است"}
            if self._last_attempt_ms is not None and now_ms - self._last_attempt_ms < MIN_REQUEST_INTERVAL_MS and not force_refresh:
                self._last_status = "throttled"
                return normalize_dxy_history(None, now_ms=now_ms) | {"reason": "برای حفظ سهمیه، درخواست تکراری DXY متوقف شد"}
            self._last_attempt_ms = now_ms
            self._last_status = "requesting"
            end = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
            start = end - timedelta(hours=HISTORY_LOOKBACK_HOURS)
            params = {
                "apiKey": self._api_key,
                "symbolCode": "DXY",
                "startTime": start.isoformat().replace("+00:00", "Z"),
                "endTime": end.isoformat().replace("+00:00", "Z"),
                "pageNumber": 1,
                "pageSize": 100,
            }
            try:
                response = self._http.get(BASE_URL, params=params, timeout=self._timeout)
            except httpx.TimeoutException:
                self._last_status = "timeout"
                self._last_error = "provider timeout"
                self._retry_after_ms = now_ms + 15 * 60_000
                return normalize_dxy_history(None, now_ms=now_ms) | {"reason": "پاسخ DXY به‌موقع نرسید"}
            except httpx.HTTPError:
                self._last_status = "network_error"
                self._last_error = "provider network error"
                self._retry_after_ms = now_ms + 15 * 60_000
                return normalize_dxy_history(None, now_ms=now_ms) | {"reason": "خطای ارتباط با سرویس DXY"}
            status_code = int(response.status_code)
            if status_code != 200:
                self._last_status = f"http_{status_code}"
                self._last_error = f"HTTP {status_code}"
                cooldown = 24 * 60 * 60_000 if status_code == 429 else (6 * 60 * 60_000 if status_code in (401, 402, 403) else 15 * 60_000)
                self._retry_after_ms = now_ms + cooldown
                reason = "سهمیه DXY تمام شده است" if status_code == 429 else "دسترسی DXY نامعتبر یا موقتاً در دسترس نیست"
                return normalize_dxy_history(None, now_ms=now_ms) | {"reason": reason}
            try:
                payload = response.json()
            except (ValueError, TypeError):
                self._last_status = "invalid_json"
                self._last_error = "invalid JSON"
                self._retry_after_ms = now_ms + 15 * 60_000
                return normalize_dxy_history(None, now_ms=now_ms) | {"reason": "پاسخ DXY قالب JSON معتبر ندارد"}
            normalized = normalize_dxy_history(payload, now_ms=now_ms)
            if normalized.get("status") != "valid":
                self._last_status = "invalid_payload"
                self._last_error = "invalid DXY payload"
                self._retry_after_ms = now_ms + 15 * 60_000
                return normalized
            self._cached = dict(normalized)
            self._cached_at_ms = now_ms
            self._retry_after_ms = None
            self._last_status = "received"
            self._last_error = None
            return normalized

    def status(self, *, now_ms: int | None = None) -> dict[str, Any]:
        now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
        with self._lock:
            age = None if self._cached_at_ms is None else max(0, now_ms - self._cached_at_ms)
            return {
                "provider": SOURCE, "configured": bool(self._api_key),
                "status": self._last_status, "last_error": self._last_error,
                "cache_fresh": age is not None and age < self._cache_ttl_ms,
                "cache_age_ms": age, "cache_ttl_ms": self._cache_ttl_ms,
                "last_attempt_ms": self._last_attempt_ms,
                "retry_after_ms": self._retry_after_ms,
                "last_success_ms": self._cached_at_ms,
                "api_key_exposed": False,
            }

    def close(self) -> None:
        if self._owns_http:
            self._http.close()
