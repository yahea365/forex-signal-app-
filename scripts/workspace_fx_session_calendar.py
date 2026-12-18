#!/usr/bin/env python3
"""Conservative weekly FX market-closure calendar; broker schedules may differ."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")

def is_weekly_fx_closed(timestamp_ms: int) -> bool:
    """Return True only for the conventional Fri 17:00–Sun 17:00 New York closure.

    The timestamp is the UTC start of an M15 bar. This does not model broker-specific
    daily breaks, holidays, early closes, or special market disruptions.
    """
    if not isinstance(timestamp_ms, int) or timestamp_ms <= 0:
        raise ValueError("timestamp_ms must be a positive Unix-millisecond integer")
    local = datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc).astimezone(NEW_YORK)
    weekday = local.weekday()  # Monday=0 ... Sunday=6
    minute_of_day = local.hour * 60 + local.minute
    if weekday == 4:  # Friday, closed at 17:00 New York
        return minute_of_day >= 17 * 60
    if weekday == 5:  # Saturday
        return True
    if weekday == 6:  # Sunday, reopens at 17:00 New York
        return minute_of_day < 17 * 60
    return False

