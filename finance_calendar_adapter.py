"""Normalize Finance Calendar Free Developer schedule responses.

Offline adapter only: no HTTP calls, API key handling, or live connectivity.
Unknown country/time/impact and incomplete provider coverage fail closed.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

SOURCE_NAME = "Finance Calendar"
SOURCE_URL = "https://www.financecalendar.com"
MAX_GENERATED_AGE_MS = 2 * 60 * 60 * 1000  # conservative guard; not a provider SLA

# Free Developer schema exposes country, not a currency field.
COUNTRY_CURRENCIES = {
    "US": {"USD"},
    "GB": {"GBP"},
    "EU": {"EUR"},
    "DE": {"EUR"},
    "FR": {"EUR"},
    "IT": {"EUR"},
    "ES": {"EUR"},
}
SUPPORTED_PAIRS = {"EURUSD": {"EUR", "USD"}, "GBPUSD": {"GBP", "USD"}}


def _parse_iso_date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _parse_utc_ms(value: Any) -> int | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None  # timezone-naive timestamps are never assumed to be UTC
    return int(parsed.astimezone(timezone.utc).timestamp() * 1000)


def _attribution_valid(payload: dict[str, Any]) -> bool:
    attribution = payload.get("attribution")
    if not isinstance(attribution, dict):
        return False
    url = attribution.get("url")
    if not isinstance(url, str):
        return False
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname in {"financecalendar.com", "www.financecalendar.com"}


def normalize_finance_calendar(
    payload: Any,
    *,
    pair: str,
    fetched_at_ms: int,
    now_ms: int,
) -> dict[str, Any]:
    """Return the internal news contract consumed by evaluate_news_context.

    A response is marked clear only when the schedule window covers the gate's
    required past/future horizon, is not truncated, has no paid-only omissions,
    has valid publisher metadata and has a fresh generated_at timestamp.
    """
    base = {
        "status": "unknown",
        "source": SOURCE_NAME,
        "checked_at": fetched_at_ms,
        "coverage_complete": False,
        "truncated": True,
        "coverage_start_ms": None,
        "coverage_end_ms": None,
        "events": [],
        "attribution": SOURCE_URL,
        "reason": "پاسخ تقویم هنوز اعتبارسنجی نشده است",
    }
    if pair not in SUPPORTED_PAIRS:
        base["reason"] = "جفت‌ارز پشتیبانی نمی‌شود"
        return base
    if not isinstance(payload, dict):
        base["reason"] = "ساختار پاسخ تقویم نامعتبر است"
        return base

    start_date = _parse_iso_date(payload.get("from"))
    end_date = _parse_iso_date(payload.get("to"))
    if start_date is None or end_date is None or end_date < start_date:
        base["reason"] = "بازه تاریخ تقویم نامعتبر است"
        return base

    generated_ms = _parse_utc_ms(payload.get("generated_at"))
    if generated_ms is None or generated_ms > now_ms or now_ms - generated_ms > MAX_GENERATED_AGE_MS:
        base["reason"] = "زمان تولید snapshot تقویم نامعتبر یا قدیمی است"
        return base
    if not _attribution_valid(payload):
        base["reason"] = "اطلاعات انتساب منبع تقویم معتبر نیست"
        return base

    events_raw = payload.get("events")
    if not isinstance(events_raw, list):
        base["reason"] = "فهرست رویدادهای تقویم وجود ندارد"
        return base

    total = payload.get("total")
    count = payload.get("count")
    truncated = payload.get("truncated")
    more_paid = payload.get("more_on_paid_plans", 0)
    completeness_ok = (
        truncated is False
        and isinstance(total, int) and not isinstance(total, bool) and total == len(events_raw)
        and isinstance(count, int) and not isinstance(count, bool) and count == len(events_raw)
        and isinstance(more_paid, int) and not isinstance(more_paid, bool) and more_paid == 0
        and len(events_raw) <= 20
    )

    start_ms = int(datetime.combine(start_date, time.min, tzinfo=timezone.utc).timestamp() * 1000)
    end_exclusive_ms = int(datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=timezone.utc).timestamp() * 1000)
    base.update({
        "coverage_start_ms": start_ms,
        "coverage_end_ms": end_exclusive_ms,
        "truncated": not completeness_ok,
        "generated_at": generated_ms,
        "response_from": start_date.isoformat(),
        "response_to": end_date.isoformat(),
        "more_on_paid_plans": more_paid if isinstance(more_paid, int) else None,
    })

    normalized_events: list[dict[str, Any]] = []
    unknown_country = False
    for row in events_raw:
        if not isinstance(row, dict):
            completeness_ok = False
            continue
        country = row.get("country")
        currencies = COUNTRY_CURRENCIES.get(country) if isinstance(country, str) else None
        if not currencies:
            # The response was requested for the pair currencies; an un-mappable
            # row means we cannot prove whether it affects this pair.
            unknown_country = True
            continue
        relevant = currencies.intersection(SUPPORTED_PAIRS[pair])
        if not relevant:
            continue
        event_date = _parse_iso_date(row.get("date"))
        if event_date is None or event_date < start_date or event_date > end_date:
            completeness_ok = False
            continue
        release_ms = _parse_utc_ms(row.get("release_at_utc"))
        status = row.get("status")
        if status == "cancelled":
            continue
        for currency in sorted(relevant):
            normalized_events.append({
                "currency": currency,
                "impact": row.get("impact"),
                "event_at_ms": release_ms,
                "all_day": row.get("all_day") is True,
                "date_utc": event_date.isoformat(),
                "name": row.get("name"),
                "provider_event_id": row.get("id"),
                "series_code": row.get("series_code"),
                "time_precision": row.get("time_precision"),
                "status": status,
                "source_url": row.get("source_url"),
                "source_name": row.get("source_name"),
                "event_url": row.get("url"),
                "source_license": row.get("source_license"),
                "source_rights": row.get("source_rights"),
                # Optional release-result fields are preserved only when the
                # provider explicitly supplies them; scheduled time is not proof
                # that an actual value has been published.
                "actual": row.get("actual"),
                "forecast": row.get("forecast"),
                "previous": row.get("previous"),
                "actual_published_at_ms": _parse_utc_ms(row.get("actual_published_at_utc")),
                "currency_bias": row.get("currency_bias"),
            })

    if unknown_country:
        completeness_ok = False
        base["reason"] = "کشور یک یا چند رویداد قابل نگاشت به ارز نیست؛ تقویم کامل فرض نمی‌شود"
    elif not completeness_ok:
        base["reason"] = "پاسخ تقویم ناقص، بریده‌شده یا دارای رکورد نامعتبر است"
    else:
        base["reason"] = "پاسخ تقویم از نظر ساختار و پوشش اولیه معتبر است"

    base["events"] = normalized_events
    base["coverage_complete"] = bool(completeness_ok)
    # The existing gate independently checks the exact required time horizon.
    # Do not set clear here if the provider's date range fails that horizon.
    if completeness_ok:
        base["status"] = "clear"
    return base
