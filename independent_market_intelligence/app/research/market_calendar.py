"""DST-safe, evidence-backed market sessions and candle boundaries.

Schedules are configuration inputs with explicit source/version identifiers.
This module does not assume broker-specific Forex session hours or fabricate
exchange calendars. Ambiguous/nonexistent local wall-clock times fail closed.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
import sqlite3
from typing import Any, Sequence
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



@dataclass(frozen=True)
class EconomicEventRevision:
    """One immutable vendor-observed revision of an economic calendar event."""
    event_id: str
    revision_id: str
    revision_number: int
    status: str  # SCHEDULED, RELEASED, CANCELLED
    title: str
    currency: str
    impact: str
    scheduled_at: str
    source_id: str
    source_record_id: str
    observed_at: str
    captured_at: str
    raw_payload: bytes
    actual: float | None = None
    forecast: float | None = None
    previous: float | None = None
    surprise_std: float | None = None
    currency_effect_sign: int | None = None
    category: str = "GENERAL"

    def validate(self) -> None:
        from .adaptive_market_intelligence import EconomicEvent
        for name in ("event_id", "revision_id", "title", "currency",
                     "source_id", "source_record_id"):
            if not str(getattr(self, name) or "").strip():
                raise ValueError(f"EVENT_REVISION_{name.upper()}_MISSING")
        if self.revision_number < 1:
            raise ValueError("EVENT_REVISION_NUMBER_INVALID")
        if self.status not in {"SCHEDULED", "RELEASED", "CANCELLED"}:
            raise ValueError("EVENT_REVISION_STATUS_INVALID")
        scheduled = _utc(self.scheduled_at, "EVENT_REVISION_SCHEDULED_AT")
        observed = _utc(self.observed_at, "EVENT_REVISION_OBSERVED_AT")
        captured = _utc(self.captured_at, "EVENT_REVISION_CAPTURED_AT")
        if captured < observed:
            raise ValueError("EVENT_REVISION_CAPTURE_BEFORE_OBSERVATION")
        if not isinstance(self.raw_payload, bytes) or not self.raw_payload:
            raise ValueError("EVENT_REVISION_RAW_PAYLOAD_REQUIRED")
        if self.status == "RELEASED":
            if self.actual is None:
                raise ValueError("RELEASED_EVENT_ACTUAL_MISSING")
            if observed < scheduled:
                raise ValueError("EVENT_ACTUAL_OBSERVED_BEFORE_SCHEDULED_TIME")
        elif self.actual is not None:
            raise ValueError("NON_RELEASED_EVENT_HAS_ACTUAL")
        if self.status == "CANCELLED" and self.forecast is not None:
            # Keep cancellation rows unambiguous; prior forecast remains in history.
            raise ValueError("CANCELLED_EVENT_FORECAST_NOT_ALLOWED")
        if self.status != "CANCELLED":
            EconomicEvent(
                self.event_id, self.title, self.currency, self.impact,
                self.scheduled_at, self.source_id, self.observed_at,
                self.actual, self.forecast, self.previous, self.surprise_std,
                self.currency_effect_sign, self.category,
            ).validate(observed)

    @property
    def raw_payload_sha256(self) -> str:
        return sha256(self.raw_payload).hexdigest()


@dataclass(frozen=True)
class EconomicEventLedgerSnapshot:
    as_of: str
    events: tuple[object, ...]
    revision_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    snapshot_id: str


class SQLiteEconomicEventLedger:
    """Append-only event revision history preserving what was known at each time."""

    def __init__(self, database_path: str = ":memory:"):
        self._db = sqlite3.connect(database_path)
        self._db.row_factory = sqlite3.Row
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS economic_event_revisions (
                event_id TEXT NOT NULL,
                revision_id TEXT NOT NULL,
                revision_number INTEGER NOT NULL,
                status TEXT NOT NULL,
                event_json TEXT NOT NULL,
                source_id TEXT NOT NULL,
                source_record_id TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                captured_at TEXT NOT NULL,
                raw_payload BLOB NOT NULL,
                raw_payload_sha256 TEXT NOT NULL,
                PRIMARY KEY (event_id, revision_id),
                UNIQUE (event_id, revision_number)
            )
        """)
        self._db.executescript("""
            CREATE TRIGGER IF NOT EXISTS economic_event_revisions_no_update
            BEFORE UPDATE ON economic_event_revisions
            BEGIN SELECT RAISE(ABORT, 'ECONOMIC_EVENT_LEDGER_APPEND_ONLY'); END;
            CREATE TRIGGER IF NOT EXISTS economic_event_revisions_no_delete
            BEFORE DELETE ON economic_event_revisions
            BEGIN SELECT RAISE(ABORT, 'ECONOMIC_EVENT_LEDGER_APPEND_ONLY'); END;
        """)
        self._db.commit()

    def append(self, revision: EconomicEventRevision) -> str:
        revision.validate()
        previous = self._db.execute("""
            SELECT revision_number, observed_at FROM economic_event_revisions
            WHERE event_id = ? ORDER BY revision_number DESC LIMIT 1
        """, (revision.event_id,)).fetchone()
        if previous is not None:
            if revision.revision_number <= int(previous["revision_number"]):
                raise ValueError("EVENT_REVISION_NUMBER_NOT_MONOTONIC")
            if _utc(revision.observed_at, "EVENT_REVISION_OBSERVED_AT") < _utc(
                previous["observed_at"], "EVENT_PREVIOUS_OBSERVED_AT"
            ):
                raise ValueError("EVENT_REVISION_OBSERVATION_TIME_REVERSED")
        payload = {
            "title": revision.title, "currency": revision.currency,
            "impact": revision.impact, "scheduled_at": revision.scheduled_at,
            "actual": revision.actual, "forecast": revision.forecast,
            "previous": revision.previous, "surprise_std": revision.surprise_std,
            "currency_effect_sign": revision.currency_effect_sign,
            "category": revision.category,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                               allow_nan=False)
        digest = revision.raw_payload_sha256
        try:
            self._db.execute("""
                INSERT INTO economic_event_revisions
                (event_id, revision_id, revision_number, status, event_json,
                 source_id, source_record_id, observed_at, captured_at,
                 raw_payload, raw_payload_sha256)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (revision.event_id, revision.revision_id, revision.revision_number,
                  revision.status, canonical, revision.source_id,
                  revision.source_record_id, _utc(revision.observed_at, "EVENT_OBSERVED_AT").isoformat(),
                  _utc(revision.captured_at, "EVENT_CAPTURED_AT").isoformat(),
                  sqlite3.Binary(revision.raw_payload), digest))
            self._db.commit()
        except sqlite3.IntegrityError as exc:
            self._db.rollback()
            raise ValueError("EVENT_REVISION_DUPLICATE") from exc
        return digest

    def snapshot_as_of(self, as_of: str | datetime) -> EconomicEventLedgerSnapshot:
        from .adaptive_market_intelligence import EconomicEvent
        now = _utc(as_of, "EVENT_LEDGER_AS_OF")
        rows = self._db.execute("""
            SELECT * FROM economic_event_revisions
            WHERE observed_at <= ? AND captured_at <= ?
            ORDER BY event_id, revision_number
        """, (now.isoformat(), now.isoformat())).fetchall()
        latest: dict[str, sqlite3.Row] = {}
        for row in rows:
            latest[row["event_id"]] = row
        events = []
        revisions = []
        sources = set()
        hashes = []
        for event_id, row in sorted(latest.items()):
            if sha256(bytes(row["raw_payload"])).hexdigest() != row["raw_payload_sha256"]:
                raise ValueError("EVENT_REVISION_RAW_PAYLOAD_HASH_MISMATCH")
            revisions.append(row["revision_id"])
            sources.add(row["source_id"])
            hashes.append((event_id, row["revision_id"], row["raw_payload_sha256"]))
            if row["status"] == "CANCELLED":
                continue
            data = json.loads(row["event_json"])
            event = EconomicEvent(
                event_id, data["title"], data["currency"], data["impact"],
                data["scheduled_at"], row["source_id"], row["observed_at"],
                data["actual"], data["forecast"], data["previous"],
                data["surprise_std"], data["currency_effect_sign"],
                data.get("category", "GENERAL"))
            # Validate the revision against the time it was actually observed.
            # At a later as-of time, a scheduled event with no released actual is
            # preserved as known-but-unconfirmed; the regime classifier then
            # fails closed rather than pretending it was a normal session.
            event.validate(_utc(row["observed_at"], "EVENT_REVISION_OBSERVED_AT"))
            events.append(event)
        snapshot_payload = {
            "as_of": now.isoformat(), "revisions": hashes,
            "revision_ids": revisions, "source_ids": sorted(sources),
        }
        snapshot_id = "EVL-" + sha256(json.dumps(snapshot_payload, sort_keys=True,
            separators=(",", ":")).encode()).hexdigest()[:24]
        return EconomicEventLedgerSnapshot(
            now.isoformat(), tuple(events), tuple(revisions), tuple(sorted(sources)),
            snapshot_id)

    def classify_as_of(
        self, as_of: str | datetime, calendar_source_ids: Sequence[str],
        relevant_currencies: Sequence[str] | None = None,
        impacts: Sequence[str] = ("HIGH",), pre_event_minutes: int = 30,
        release_window_minutes: int = 2, post_event_minutes: int = 30,
    ):
        from .adaptive_market_intelligence import classify_event_state
        snapshot = self.snapshot_as_of(as_of)
        return classify_event_state(
            as_of, snapshot.events,
            tuple(sorted(set(calendar_source_ids) | set(snapshot.source_ids))),
            relevant_currencies, impacts, pre_event_minutes,
            release_window_minutes, post_event_minutes, True,
            snapshot.revision_ids, snapshot.snapshot_id)

    def close(self) -> None:
        self._db.close()
