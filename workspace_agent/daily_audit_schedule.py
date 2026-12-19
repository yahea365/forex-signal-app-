"""Local-time scheduler for the once-per-day Workspace audit cutoff."""
from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo


def due_audit_day(now: datetime | None = None, timezone_name: str = "Europe/Berlin",
                  cutoff: time = time(22, 30),
                  completed_days: set[str] | None = None) -> str | None:
    """Return one due day; optionally catch up yesterday after worker downtime."""
    zone = ZoneInfo(timezone_name)
    current = datetime.now(zone) if now is None else (
        now.astimezone(zone) if now.tzinfo is not None else now.replace(tzinfo=zone)
    )
    completed = completed_days or set()
    yesterday = (current.date() - timedelta(days=1)).isoformat()
    if completed_days is not None and yesterday not in completed:
        return yesterday
    if current.timetz().replace(tzinfo=None) < cutoff:
        return None
    today = current.date().isoformat()
    return None if today in completed else today
