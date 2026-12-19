"""DST-safe, evidence-backed market sessions and candle boundaries.

Schedules are configuration inputs with explicit source/version identifiers.
This module does not assume broker-specific Forex session hours or fabricate
exchange calendars. Ambiguous/nonexistent local wall-clock times fail closed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
from typing import Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .adaptive_market_intelligence import CandleWindow, SESSIONS


def _utc(value: str | datetime, field: str) -> datetime:
    try:
        result = value if isinstance(value, datetime) else datetime.fromisoformat(
            str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field}_INVALID") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"{field}_TIMEZONE_REQUIRED")
    return result.astimezone(timezone.utc)


def _local_time(value: str, field: str) -> time:
    try:
        parsed = time.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field}_INVALID") from exc
    if parsed.tzinfo is not None:
        raise ValueError(f"{field}_MUST_BE_LOCAL_WALL_TIME")
    return parsed


def _strict_localize(day: date, wall_time: time, zone: ZoneInfo, field: str) -> datetime:
    naive = datetime.combine(day, wall_time)
    candidates = [naive.replace(tzinfo=zone, fold=fold) for fold in (0, 1)]
    valid = [candidate for candidate in candidates
             if candidate.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
             == naive]
    if not valid:
        raise ValueError(f"{field}_NONEXISTENT_LOCAL_TIME")
    offsets = {candidate.utcoffset() for candidate in valid}
    if len(offsets) > 1:
        raise ValueError(f"{field}_AMBIGUOUS_LOCAL_TIME")
    return valid[0]


@dataclass(frozen=True)
class SessionSchedule:
    session: str
    timezone_name: str
    weekdays: tuple[int, ...]
    opens_local: str
    closes_local: str
    source_id: str
    version: str
    holidays: tuple[str, ...] = ()

    def validate(self) -> None:
        if self.session not in {"ASIA", "LONDON", "NEW_YORK"}:
            raise ValueError("SESSION_SCHEDULE_NAME_INVALID")
        try:
            ZoneInfo(self.timezone_name)
        except (ZoneInfoNotFoundError, TypeError) as exc:
            raise ValueError("SESSION_TIMEZONE_UNKNOWN") from exc
        if not self.weekdays or any(day not in range(7) for day in self.weekdays):
            raise ValueError("SESSION_WEEKDAYS_INVALID")
        if len(set(self.weekdays)) != len(self.weekdays):
            raise ValueError("SESSION_WEEKDAYS_DUPLICATED")
        opening = _local_time(self.opens_local, "SESSION_OPEN")
        closing = _local_time(self.closes_local, "SESSION_CLOSE")
        if opening == closing:
            raise ValueError("SESSION_OPEN_CLOSE_EQUAL_UNSUPPORTED")
        if not self.source_id.strip() or not self.version.strip():
            raise ValueError("SESSION_SCHEDULE_PROVENANCE_MISSING")
        for holiday in self.holidays:
            try:
                date.fromisoformat(holiday)
            except ValueError as exc:
                raise ValueError("SESSION_HOLIDAY_DATE_INVALID") from exc


@dataclass(frozen=True)
class ActiveSessionWindow:
    session: str
    starts_at: str
    closes_at: str
    timezone_name: str
    schedule_source_id: str
    schedule_version: str


@dataclass(frozen=True)
class SessionCalendarSnapshot:
    as_of: str
    session: str
    active_sessions: tuple[str, ...]
    windows: tuple[ActiveSessionWindow, ...]
    source_ids: tuple[str, ...]
    schedule_versions: tuple[str, ...]
    verified: bool = True

    @property
    def snapshot_id(self) -> str:
        payload = {
            "as_of": self.as_of, "session": self.session,
            "active_sessions": list(self.active_sessions),
            "windows": [window.__dict__ for window in self.windows],
            "source_ids": list(self.source_ids),
            "schedule_versions": list(self.schedule_versions),
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return "CAL-" + sha256(canonical.encode()).hexdigest()[:24]


class DSTSafeSessionCalendar:
    """Classify a timestamp using only explicitly supplied session schedules."""

    def classify(self, as_of: str | datetime,
                 schedules: Sequence[SessionSchedule]) -> SessionCalendarSnapshot:
        now = _utc(as_of, "SESSION_AS_OF")
        if not schedules:
            raise ValueError("SESSION_SCHEDULES_MISSING")
        names: set[str] = set()
        windows: list[ActiveSessionWindow] = []
        for schedule in schedules:
            schedule.validate()
            if schedule.session in names:
                raise ValueError("DUPLICATE_SESSION_SCHEDULE")
            names.add(schedule.session)
            zone = ZoneInfo(schedule.timezone_name)
            local_now = now.astimezone(zone)
            open_time = _local_time(schedule.opens_local, "SESSION_OPEN")
            close_time = _local_time(schedule.closes_local, "SESSION_CLOSE")
            for start_day in (local_now.date() - timedelta(days=1), local_now.date()):
                if start_day.weekday() not in schedule.weekdays:
                    continue
                if start_day.isoformat() in schedule.holidays:
                    continue
                start_local = _strict_localize(start_day, open_time, zone, "SESSION_OPEN")
                close_day = start_day
                if close_time <= open_time:
                    close_day += timedelta(days=1)
                end_local = _strict_localize(close_day, close_time, zone, "SESSION_CLOSE")
                start_utc, end_utc = start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)
                if start_utc <= now < end_utc:
                    windows.append(ActiveSessionWindow(
                        schedule.session, start_utc.isoformat(), end_utc.isoformat(),
                        schedule.timezone_name, schedule.source_id, schedule.version))
        active = tuple(sorted(window.session for window in windows))
        session = "OVERLAP" if len(active) > 1 else active[0] if active else "OFF_HOURS"
        return SessionCalendarSnapshot(
            now.isoformat(), session, active, tuple(sorted(
                windows, key=lambda window: window.session)),
            tuple(sorted({schedule.source_id for schedule in schedules})),
            tuple(sorted({schedule.version for schedule in schedules})),
        )


@dataclass(frozen=True)
class CandleSchedule:
    symbol: str
    timeframe: str
    interval_seconds: int
    anchor_at: str
    source_id: str
    version: str

    def validate(self) -> None:
        if not self.symbol.strip() or not self.timeframe.strip():
            raise ValueError("CANDLE_SCHEDULE_SYMBOL_OR_TIMEFRAME_MISSING")
        if self.interval_seconds <= 0:
            raise ValueError("CANDLE_INTERVAL_INVALID")
        _utc(self.anchor_at, "CANDLE_ANCHOR")
        if not self.source_id.strip() or not self.version.strip():
            raise ValueError("CANDLE_SCHEDULE_PROVENANCE_MISSING")


def build_current_candle_window(as_of: str | datetime,
                                schedule: CandleSchedule) -> CandleWindow:
    """Calculate a live candle interval from an explicit UTC anchor and duration."""
    schedule.validate()
    now = _utc(as_of, "CANDLE_AS_OF")
    anchor = _utc(schedule.anchor_at, "CANDLE_ANCHOR")
    if anchor > now:
        raise ValueError("CANDLE_ANCHOR_IN_FUTURE")
    elapsed = (now - anchor).total_seconds()
    periods = int(elapsed // schedule.interval_seconds)
    start = anchor + timedelta(seconds=periods * schedule.interval_seconds)
    end = start + timedelta(seconds=schedule.interval_seconds)
    return CandleWindow(schedule.timeframe, start.isoformat(), end.isoformat(),
                        f"{schedule.source_id}:{schedule.version}")
