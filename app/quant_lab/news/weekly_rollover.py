"""Weekly economic-news rollover for ELIA QUANT.

Saturday is the first day of the application week (Asia/Tehran). Active
calendar rows are scoped to that week; older rows are archived, never deleted.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

NEWS_TZ = ZoneInfo(os.environ.get("ELIA_QUANT_NEWS_TIMEZONE", "Asia/Tehran"))
DB_PATH = Path(os.environ.get("ELIA_QUANT_NEWS_DB", "/data/elia_quant_news_history.sqlite3"))
CURRENCIES = {"USD", "EUR", "GBP", "JPY"}


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS economic_news (
            event_id TEXT PRIMARY KEY,
            event_date TEXT NOT NULL,
            week_start TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('active','archived')),
            event_json TEXT NOT NULL,
            first_seen_ms INTEGER NOT NULL,
            last_seen_ms INTEGER NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_economic_news_week ON economic_news(week_start,status,event_date)")
    return conn


def _week_start(now: datetime | None = None) -> date:
    local = (now or datetime.now(timezone.utc)).astimezone(NEWS_TZ)
    return local.date() - timedelta(days=(local.weekday() - 5) % 7)


def _event_date(event: dict[str, Any]) -> date | None:
    raw = event.get("timestamp") or event.get("time") or event.get("datetime") or event.get("event_ts")
    if raw is not None:
        try:
            if isinstance(raw, (int, float)) or str(raw).strip().replace(".", "", 1).isdigit():
                number = float(raw)
                dt = datetime.fromtimestamp(number / 1000 if number > 10**11 else number, timezone.utc)
            else:
                dt = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(NEWS_TZ).date()
        except (ValueError, TypeError, OverflowError, OSError):
            pass
    raw_day = event.get("date_utc") or event.get("date")
    if raw_day:
        try:
            return date.fromisoformat(str(raw_day)[:10])
        except ValueError:
            return None
    return None


def _currency(event: dict[str, Any]) -> str:
    raw = str(event.get("currency") or event.get("country_currency") or event.get("country") or "").upper()
    return {"UNITED STATES":"USD", "US":"USD", "USA":"USD", "EURO AREA":"EUR",
            "EU":"EUR", "EUROZONE":"EUR", "UNITED KINGDOM":"GBP", "UK":"GBP",
            "JAPAN":"JPY", "JP":"JPY"}.get(raw, raw)


def _identity(event: dict[str, Any], event_day: date) -> str:
    explicit = event.get("id") or event.get("event_id")
    if explicit is not None:
        return str(explicit)
    raw = "|".join((str(event.get("currency") or event.get("country") or ""),
                    str(event.get("name") or event.get("title") or ""),
                    str(event.get("timestamp") or event.get("time") or event.get("datetime") or event_day.isoformat())))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sync_weekly_news(news: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any]:
    """Archive prior weeks and upsert validated current-week events without data loss."""
    local_now = (now or datetime.now(timezone.utc)).astimezone(NEWS_TZ)
    week = _week_start(local_now)
    week_key = week.isoformat()
    now_ms = int(local_now.timestamp() * 1000)
    source_news = news if isinstance(news, dict) else {}
    incoming = source_news.get("events") if isinstance(source_news.get("events"), list) else []
    conn = _connect()
    try:
        with conn:
            conn.execute("UPDATE economic_news SET status='archived' WHERE week_start<>? AND status='active'", (week_key,))
            for event in incoming:
                if not isinstance(event, dict) or _currency(event) not in CURRENCIES:
                    continue
                day = _event_date(event)
                if day is None or not (week <= day < week + timedelta(days=7)):
                    continue
                event_id = _identity(event, day)
                conn.execute("""
                    INSERT INTO economic_news(event_id,event_date,week_start,status,event_json,first_seen_ms,last_seen_ms)
                    VALUES(?,?,?,'active',?,?,?)
                    ON CONFLICT(event_id) DO UPDATE SET
                      event_date=excluded.event_date, week_start=excluded.week_start,
                      status='active', event_json=excluded.event_json, last_seen_ms=excluded.last_seen_ms
                """, (event_id, day.isoformat(), week_key,
                      json.dumps(event, ensure_ascii=False, separators=(",", ":")), now_ms, now_ms))
        rows = conn.execute(
            "SELECT event_json FROM economic_news WHERE week_start=? AND status='active' ORDER BY event_date,event_id",
            (week_key,)).fetchall()
        archived = conn.execute("SELECT COUNT(*) AS n FROM economic_news WHERE status='archived'").fetchone()["n"]
        return {
            **source_news,
            "events": [json.loads(row["event_json"]) for row in rows],
            "week_start": week_key,
            "week_end": (week + timedelta(days=6)).isoformat(),
            "rollover_day": "SATURDAY",
            "timezone": str(NEWS_TZ),
            "archived_event_count": int(archived),
            "weekly_rollover_state": "ACTIVE_WEEK_ARCHIVED_HISTORY_PRESERVED",
            "execution_enabled": False,
        }
    finally:
        conn.close()


def get_weekly_news(now: datetime | None = None) -> dict[str, Any]:
    return sync_weekly_news({}, now=now)
