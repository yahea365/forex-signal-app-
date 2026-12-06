"""Conservative Finance Calendar Free Developer HTTP client.

Network access is opt-in: the client requires FC_API_KEY. Responses are cached
in memory to protect the small Free Developer allowance. No key is logged or
placed in a URL. This module does not claim that a response is complete for a
trading decision; the adapter and market-context gate make that decision.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from finance_calendar_adapter import normalize_finance_calendar

BASE_URL = "https://www.financecalendar.com/wp-json/fc/v1/calendar"
SOURCE = "Finance Calendar"
DEFAULT_CACHE_TTL_SECONDS = 3 * 60 * 60
REQUEST_TIMEOUT_SECONDS = 8.0


class FinanceCalendarClientError(RuntimeError):
    """Safe-to-display provider error; never contains credentials."""


class FinanceCalendarClient:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        http_client: Any | None = None,
        cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
        timeout_seconds: float = REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        self._api_key = (api_key if api_key is not None else os.getenv("FC_API_KEY", "")).strip()
        self._http = http_client or httpx.Client(timeout=timeout_seconds)
        self._owns_http = http_client is None
        self._cache_ttl = max(60, int(cache_ttl_seconds))
        self._timeout = timeout_seconds
        self._lock = threading.RLock()
        self._cached_payload: dict[str, Any] | None = None
        self._cached_at_ms: int | None = None
        self._last_attempt_ms: int | None = None
        self._retry_after_ms: int | None = None
        self._last_status = "not_started"
        self._last_error: str | None = None

    @staticmethod
    def _utc_window(now_ms: int) -> tuple[str, str]:
        today = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).date()
        end = today + timedelta(days=6)
        return today.isoformat(), end.isoformat()

    def _unknown(self, pair: str, now_ms: int, reason: str) -> dict[str, Any]:
        result = normalize_finance_calendar(None, pair=pair, fetched_at_ms=now_ms, now_ms=now_ms)
        result["status"] = "unknown"
        result["coverage_complete"] = False
        result["reason"] = reason
        result["client_status"] = self._last_status
        return result

    def fetch(self, pair: str, *, now_ms: int | None = None, force_refresh: bool = False) -> dict[str, Any]:
        now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
        if pair not in {"EURUSD", "GBPUSD"}:
            return self._unknown(pair, now_ms, "جفت‌ارز پشتیبانی نمی‌شود")
        if not self._api_key:
            self._last_status = "missing_api_key"
            self._last_error = "FC_API_KEY is not configured"
            return self._unknown(pair, now_ms, "کلید تقویم تنظیم نشده است؛ اخبار تأیید نمی‌شوند")

        start_date, end_date = self._utc_window(now_ms)
        with self._lock:
            cached_ok = (
                self._cached_payload is not None
                and self._cached_at_ms is not None
                and 0 <= now_ms - self._cached_at_ms < self._cache_ttl * 1000
            )
            if cached_ok and not force_refresh:
                payload = self._cached_payload
                fetched_at = self._cached_at_ms
                self._last_status = "cache_hit"
            else:
                # Provider/quota errors trigger a long cooldown; scan cycles must
                # never turn a failing endpoint into a request storm.
                if self._retry_after_ms is not None and now_ms < self._retry_after_ms and not force_refresh:
                    return self._unknown(pair, now_ms, "سرویس در دوره انتظار پس از خطا است؛ برای حفظ سهمیه درخواست تکرار نشد")
                if self._last_attempt_ms is not None and not force_refresh:
                    if now_ms - self._last_attempt_ms < 60_000:
                        return self._unknown(pair, now_ms, "درخواست اخیر انجام شده؛ برای جلوگیری از مصرف سهمیه، تلاش مجدد متوقف شد")
                self._last_attempt_ms = now_ms
                self._last_status = "requesting"
                try:
                    response = self._http.get(
                        BASE_URL,
                        params={"from": start_date, "to": end_date, "country": "US,GB,EU", "format": "json"},
                        headers={"X-API-Key": self._api_key, "Accept": "application/json"},
                        timeout=self._timeout,
                    )
                except httpx.TimeoutException:
                    self._last_status = "timeout"
                    self._last_error = "provider timeout"
                    self._retry_after_ms = now_ms + 15 * 60_000
                    return self._unknown(pair, now_ms, "پاسخ تقویم به‌موقع نرسید؛ خبرها تأیید نمی‌شوند")
                except httpx.HTTPError:
                    self._last_status = "network_error"
                    self._last_error = "provider network error"
                    self._retry_after_ms = now_ms + 15 * 60_000
                    return self._unknown(pair, now_ms, "خطای ارتباط با سرویس تقویم؛ خبرها تأیید نمی‌شوند")
                status_code = int(response.status_code)
                if status_code != 200:
                    labels = {
                        400: "پارامترهای درخواست تقویم نامعتبر است",
                        401: "کلید تقویم نامعتبر یا غایب است",
                        402: "برای این دسترسی فعال‌سازی پلن لازم است",
                        403: "دسترسی تقویم برای این کلید مجاز نیست",
                        429: "سهمیه درخواست تقویم تمام شده است",
                    }
                    self._last_status = f"http_{status_code}"
                    self._last_error = f"HTTP {status_code}"
                    cooldown_ms = 24 * 60 * 60_000 if status_code == 429 else (6 * 60 * 60_000 if status_code in (401, 402, 403) else 15 * 60_000)
                    self._retry_after_ms = now_ms + cooldown_ms
                    reason = labels.get(status_code, "سرویس تقویم موقتاً در دسترس نیست")
                    return self._unknown(pair, now_ms, reason)
                try:
                    body = response.json()
                except (ValueError, TypeError):
                    self._last_status = "invalid_json"
                    self._last_error = "invalid JSON response"
                    self._retry_after_ms = now_ms + 15 * 60_000
                    return self._unknown(pair, now_ms, "پاسخ سرویس تقویم JSON معتبر نیست")
                if not isinstance(body, dict):
                    self._last_status = "invalid_payload"
                    self._last_error = "non-object JSON response"
                    self._retry_after_ms = now_ms + 15 * 60_000
                    return self._unknown(pair, now_ms, "ساختار پاسخ سرویس تقویم نامعتبر است")
                self._cached_payload = body
                self._cached_at_ms = now_ms
                payload = body
                fetched_at = now_ms
                self._last_status = "received"
                self._last_error = None
                self._retry_after_ms = None

        normalized = normalize_finance_calendar(payload, pair=pair, fetched_at_ms=fetched_at, now_ms=now_ms)
        # checked_at means the local application revalidated the cached payload now;
        # generated_at remains the provider's original timestamp and is independently
        # bounded by the adapter. This does not make old provider data fresh.
        normalized["checked_at"] = now_ms
        normalized["provider_fetched_at"] = fetched_at
        normalized["client_status"] = self._last_status
        # Keep the adapter's fail-closed status; HTTP 200 is not proof of completeness.
        return normalized

    def status(self, *, now_ms: int | None = None) -> dict[str, Any]:
        now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
        with self._lock:
            age_ms = None if self._cached_at_ms is None else max(0, now_ms - self._cached_at_ms)
            fresh = age_ms is not None and age_ms < self._cache_ttl * 1000
            return {
                "provider": SOURCE,
                "configured": bool(self._api_key),
                "status": self._last_status,
                "last_error": self._last_error,
                "cache_fresh": fresh,
                "cache_age_ms": age_ms,
                "cache_ttl_seconds": self._cache_ttl,
                "last_attempt_ms": self._last_attempt_ms,
                "retry_after_ms": self._retry_after_ms,
                "last_success_ms": self._cached_at_ms,
                "api_key_exposed": False,
            }

    def close(self) -> None:
        if self._owns_http:
            self._http.close()
