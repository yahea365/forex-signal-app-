from datetime import datetime, timezone

import pytest

from app.research.market_calendar import (
    CandleSchedule, DSTSafeSessionCalendar, SessionSchedule,
    build_current_candle_window,
)


def schedule(name, zone, opening, closing, weekdays=(0, 1, 2, 3, 4), **kwargs):
    return SessionSchedule(name, zone, weekdays, opening, closing,
                           kwargs.get("source_id", f"calendar-{name.lower()}"),
                           kwargs.get("version", "v1"),
                           kwargs.get("holidays", ()))


def test_london_session_tracks_dst_without_hardcoded_utc_offset():
    calendar = DSTSafeSessionCalendar()
    winter = calendar.classify("2026-12-21T08:30:00Z", [
        schedule("LONDON", "Europe/London", "08:00", "17:00")])
    summer = calendar.classify("2026-07-20T07:30:00Z", [
        schedule("LONDON", "Europe/London", "08:00", "17:00")])
    assert winter.session == "LONDON"
    assert summer.session == "LONDON"
    assert winter.windows[0].starts_at == "2026-12-21T08:00:00+00:00"
    assert summer.windows[0].starts_at == "2026-07-20T07:00:00+00:00"


def test_new_york_session_tracks_us_dst_independently():
    snapshot = DSTSafeSessionCalendar().classify("2026-03-09T13:45:00Z", [
        schedule("NEW_YORK", "America/New_York", "09:30", "16:00")])
    assert snapshot.session == "NEW_YORK"
    assert snapshot.windows[0].starts_at == "2026-03-09T13:30:00+00:00"


def test_london_new_york_overlap_is_explicit():
    snapshot = DSTSafeSessionCalendar().classify("2026-12-21T14:00:00Z", [
        schedule("LONDON", "Europe/London", "08:00", "17:00"),
        schedule("NEW_YORK", "America/New_York", "08:00", "17:00")])
    assert snapshot.session == "OVERLAP"
    assert snapshot.active_sessions == ("LONDON", "NEW_YORK")


def test_off_hours_and_holiday_are_not_mislabeled_as_active():
    calendar = DSTSafeSessionCalendar()
    holiday = calendar.classify("2026-12-21T10:00:00Z", [
        schedule("LONDON", "Europe/London", "08:00", "17:00",
                 holidays=("2026-12-21",))])
    off_hours = calendar.classify("2026-12-21T19:00:00Z", [
        schedule("LONDON", "Europe/London", "08:00", "17:00")])
    assert holiday.session == "OFF_HOURS"
    assert off_hours.session == "OFF_HOURS"


def test_overnight_session_is_resolved_from_previous_local_start_day():
    snapshot = DSTSafeSessionCalendar().classify("2026-12-21T20:00:00Z", [
        schedule("ASIA", "Asia/Tokyo", "22:00", "06:00")])
    assert snapshot.session == "ASIA"
    assert snapshot.windows[0].starts_at == "2026-12-21T13:00:00+00:00"


def test_ambiguous_and_nonexistent_dst_wall_times_fail_closed():
    calendar = DSTSafeSessionCalendar()
    with pytest.raises(ValueError, match="AMBIGUOUS_LOCAL_TIME"):
        calendar.classify("2026-10-25T00:45:00Z", [
            schedule("LONDON", "Europe/London", "01:30", "03:00",
                     weekdays=(6,))])
    with pytest.raises(ValueError, match="NONEXISTENT_LOCAL_TIME"):
        calendar.classify("2026-03-29T01:00:00Z", [
            schedule("LONDON", "Europe/London", "01:30", "03:00",
                     weekdays=(6,))])


def test_candle_window_is_derived_from_explicit_interval_and_anchor():
    plan = CandleSchedule("EURUSD", "M5", 300,
        "2026-12-19T00:00:00Z", "vendor-candle-grid", "v2")
    current = build_current_candle_window("2026-12-19T08:02:30Z", plan)
    boundary = build_current_candle_window("2026-12-19T08:05:00Z", plan)
    assert current.starts_at == "2026-12-19T08:00:00+00:00"
    assert current.closes_at == "2026-12-19T08:05:00+00:00"
    assert boundary.starts_at == "2026-12-19T08:05:00+00:00"
    assert boundary.closes_at == "2026-12-19T08:10:00+00:00"


def test_candle_schedule_rejects_future_anchor_and_missing_provenance():
    plan = CandleSchedule("EURUSD", "M5", 300,
        "2026-12-19T09:00:00Z", "vendor-grid", "v1")
    with pytest.raises(ValueError, match="CANDLE_ANCHOR_IN_FUTURE"):
        build_current_candle_window("2026-12-19T08:00:00Z", plan)
    invalid = CandleSchedule("EURUSD", "M5", 300,
        "2026-12-19T00:00:00Z", "", "")
    with pytest.raises(ValueError, match="CANDLE_SCHEDULE_PROVENANCE_MISSING"):
        build_current_candle_window("2026-12-19T08:00:00Z", invalid)



def test_snapshot_id_changes_when_session_schedule_provenance_changes():
    calendar = DSTSafeSessionCalendar()
    first = calendar.classify("2026-12-21T09:00:00Z", [
        schedule("LONDON", "Europe/London", "08:00", "17:00",
                 source_id="provider-a", version="v1")])
    second = calendar.classify("2026-12-21T09:00:00Z", [
        schedule("LONDON", "Europe/London", "08:00", "17:00",
                 source_id="provider-b", version="v1")])
    assert first.snapshot_id != second.snapshot_id
    assert first.source_ids == ("provider-a",)
