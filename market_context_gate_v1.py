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
HIGH_IMPACT_PRE_MS = 30 * 60_000
HIGH_IMPACT_POST_MS = 15 * 60_000

PAIR_CURRENCIES = {
    "EURUSD": {"EUR", "USD"},
    "GBPUSD": {"GBP", "USD"},
    "USDJPY": {"USD", "JPY"},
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
    """Validate calendar coverage without stopping signals before a release.

    High-impact pre-release events are watch-only. The Quant adapter applies a
    separate post-release gate using actual-vs-forecast data and the first
    closed M5 reaction. Unknown calendar coverage/impact still fails closed.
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
    pre_release = []
    post_release = []
    unknown_time = []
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
                return False, "اهمیت یک رویداد مرتبط مشخص نیست؛ داده تقویم قابل اتکا نیست", {"status": "unknown"}
            continue
        if event_at is None:
            if impact == "high" and all_day and isinstance(event.get("date_utc"), str):
                try:
                    event_date = datetime.fromisoformat(event["date_utc"]).date()
                    today_utc = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).date()
                    if event_date == today_utc:
                        unknown_time.append(str(event.get("name") or "high-impact event"))
                except ValueError:
                    return False, "تاریخ رویداد تمام‌روزه نامعتبر است", {"status": "unknown"}
            elif impact == "high":
                unknown_time.append(str(event.get("name") or "high-impact event"))
            continue
        if not (start <= event_at <= end):
            return False, "زمان یکی از رویدادها خارج از پوشش اعلام‌شده تقویم است", {"status": "unknown"}
        delta = event_at - now_ms
        if impact == "high" and 0 <= delta <= HIGH_IMPACT_PRE_MS:
            pre_release.append({"name": event.get("name"), "currency": currency,
                                "event_at_ms": event_at, "minutes_to_release": round(delta / 60000, 1)})
        elif impact == "high" and -HIGH_IMPACT_POST_MS <= delta < 0:
            post_release.append({"name": event.get("name"), "currency": currency,
                                 "event_at_ms": event_at, "minutes_since_release": round(-delta / 60000, 1)})

    if post_release:
        status = "post_release_observation"
        reason = "خبر منتشر شده؛ داده واقعی و واکنش کندل بسته M5 باید بررسی شود."
    elif pre_release:
        status = "pre_release_watch"
        reason = "خبر پراثر نزدیک است؛ پایش فعال است و توقف پیش از انتشار اعمال نمی‌شود."
    elif unknown_time:
        status = "high_impact_time_unknown_watch"
        reason = "رویداد پراثر با ساعت نامشخص فقط هشدار است؛ توقف تمام‌روزه اعمال نمی‌شود."
    else:
        status = "clear"
        reason = "تقویم کامل است و رویداد پراثر در پنجره پایش شناسایی نشد."
    return True, reason, {"status": status, "pre_release_events": pre_release,
                          "post_release_events": post_release,
                          "unknown_time_watch": unknown_time,
                          "pre_release_block_enabled": False}
