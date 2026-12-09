"""Fail-closed validators for DXY and economic-calendar context.

This module normalizes already-fetched provider data. It does not fetch data,
claim live connectivity, or place orders.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any

MAX_DXY_AGE_MS = 60 * 60_000
MAX_NEWS_AGE_MS = 5 * 60_000
NEWS_COVERAGE_FUTURE_MS = 6 * 60 * 60_000
NEWS_COVERAGE_PAST_MS = 15 * 60_000
HIGH_IMPACT_CONTEXT_PRE_MS = 30 * 60_000
HIGH_IMPACT_CONTEXT_POST_MS = 15 * 60_000

PAIR_CURRENCIES = {
    "EURUSD": {"EUR", "USD"},
    "GBPUSD": {"GBP", "USD"},
}


def _valid_source(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _valid_ts(value: Any, now_ms: int, max_age_ms: int) -> bool:
    return (isinstance(value, int) and not isinstance(value, bool)
            and 0 <= now_ms - value <= max_age_ms)


def validate_dxy_context(dxy: Any, now_ms: int) -> tuple[bool, str]:
    """Require sourced, fresh DXY level and a declared calculation timeframe."""
    if not isinstance(dxy, dict):
        return False, "ساختار DXY موجود نیست"
    status = dxy.get("status")
    if status is not None and status not in ("valid", "ok", "fresh", "received"):
        return False, "وضعیت منبع DXY معتبر نیست"
    if dxy.get("trend") not in ("BUY", "SELL", "NEUTRAL"):
        return False, "جهت DXY معتبر نیست"
    if not _valid_ts(dxy.get("ts"), now_ms, MAX_DXY_AGE_MS):
        return False, "زمان DXY قدیمی یا نامعتبر است"
    if not _valid_source(dxy.get("source")):
        return False, "منبع DXY مشخص نیست"
    value = dxy.get("value")
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value <= 0:
        return False, "سطح عددی DXY معتبر نیست"
    if dxy.get("timeframe") not in ("M15", "H1", "H4", "D1"):
        return False, "تایم‌فریم DXY مشخص یا پشتیبانی‌شده نیست"
    if not _valid_source(dxy.get("method")):
        return False, "روش محاسبه جهت DXY مشخص نیست"
    return True, "DXY معتبر است"


def _event_time_ms(event: dict[str, Any]) -> int | None:
    value = event.get("event_at_ms")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def evaluate_news_context(news: Any, pair: str, now_ms: int) -> tuple[bool, str, dict[str, Any]]:
    """Validate calendar integrity; high-impact timing is caution context, never a trade lock.

    Missing, partial, stale or truncated calendars fail closed as unavailable
    context. A valid high-impact event in the near-release window is returned
    as a caution overlay without blocking otherwise valid technical setups.
    """
    if pair not in PAIR_CURRENCIES:
        return False, "جفت‌ارز برای فیلتر اخبار پشتیبانی نمی‌شود", {"status": "unknown"}
    if not isinstance(news, dict):
        return False, "ساختار تقویم اقتصادی موجود نیست", {"status": "unknown"}
    if news.get("status") != "clear":
        return False, "وضعیت تقویم اقتصادی تأییدشده نیست", {"status": "unknown"}
    if not _valid_source(news.get("source")):
        return False, "منبع تقویم اقتصادی مشخص نیست", {"status": "unknown"}
    if not _valid_ts(news.get("checked_at"), now_ms, MAX_NEWS_AGE_MS):
        return False, "بررسی تقویم اقتصادی قدیمی یا نامعتبر است", {"status": "unknown"}
    if news.get("coverage_complete") is not True or news.get("truncated") is True:
        return False, "پوشش تقویم کامل نیست یا نتایج ناقص/بریده شده‌اند", {"status": "unknown"}
    start = news.get("coverage_start_ms")
    end = news.get("coverage_end_ms")
    if (not isinstance(start, int) or isinstance(start, bool)
            or not isinstance(end, int) or isinstance(end, bool)
            or start > now_ms - NEWS_COVERAGE_PAST_MS
            or end < now_ms + NEWS_COVERAGE_FUTURE_MS
            or end <= start):
        return False, "بازه پوشش تقویم برای زمان فعلی کافی نیست", {"status": "unknown"}
    events = news.get("events")
    if not isinstance(events, list):
        return False, "فهرست رویدادهای اقتصادی موجود نیست", {"status": "unknown"}

    currencies = PAIR_CURRENCIES[pair]
    caution_event = None
    for event in events:
        if not isinstance(event, dict):
            return False, "ساختار یکی از رویدادهای تقویم نامعتبر است", {"status": "unknown"}
        currency = event.get("currency")
        if currency not in currencies:
            continue
        impact = str(event.get("impact", "")).strip().lower()
        event_at = _event_time_ms(event)
        all_day = event.get("all_day") is True
        if impact not in ("high", "medium", "low"):
            if event_at is None or now_ms - NEWS_COVERAGE_PAST_MS <= event_at <= now_ms + NEWS_COVERAGE_FUTURE_MS:
                return False, "اهمیت یک رویداد مرتبط مشخص نیست؛ برای احتیاط معامله مسدود شد", {"status": "unknown"}
            continue
        if event_at is None:
            # All-day / date-only high-impact events cannot safely be timed.
            date_text = event.get("date_utc")
            if impact == "high" and all_day and isinstance(date_text, str):
                try:
                    event_date = datetime.fromisoformat(date_text).date()
                    today_utc = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).date()
                    if event_date == today_utc:
                        caution_event = {"status": "caution", "event": event.get("name"),
                                         "currency": currency, "impact": impact,
                                         "event_at_ms": None,
                                         "reason": "رویداد پراثر تمام‌روزه است و ساعت انتشار مشخص نیست."}
                except ValueError:
                    return False, "تاریخ رویداد تمام‌روزه نامعتبر است", {"status": "unknown"}
            elif impact == "high":
                return False, "زمان رویداد پراثر مشخص نیست؛ معامله مسدود شد", {"status": "unknown"}
            continue
        if not (start <= event_at <= end):
            return False, "زمان یکی از رویدادها خارج از پوشش اعلام‌شده تقویم است", {"status": "unknown"}
        delta = event_at - now_ms
        if (impact == "high"
                and -HIGH_IMPACT_CONTEXT_POST_MS <= delta <= HIGH_IMPACT_CONTEXT_PRE_MS
                and caution_event is None):
            caution_event = {
                "status": "caution", "event": event.get("name"),
                "currency": currency, "impact": impact, "event_at_ms": event_at,
                "minutes_until": round(delta / 60_000, 1),
                "reason": "رویداد پراثر نزدیک است؛ فقط هشدار زمینه‌ای، بدون قفل زمانی.",
            }

    if caution_event:
        return True, "تقویم معتبر است؛ رویداد پراثر فقط هشدار زمینه‌ای است و قفل زمانی ندارد", caution_event
    return True, "تقویم کامل است و رویداد پراثر نزدیک شناسایی نشد", {"status": "clear"}
