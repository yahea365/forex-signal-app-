"""Local-time scheduler for the once-per-day Workspace audit cutoff."""
from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo


def due_audit_day(now: datetime | None = None, timezone_name: str = "Europe/Berlin",
                  cutoff: time = time(22, 30)) -> str | None:
    zone = ZoneInfo(timezone_name)
    current = datetime.now(zone) if now is None else (
        now.astimezone(zone) if now.tzinfo is not None else now.replace(tzinfo=zone)
    )
    if current.timetz().replace(tzinfo=None) < cutoff:
        return None
    return current.date().isoformat()
