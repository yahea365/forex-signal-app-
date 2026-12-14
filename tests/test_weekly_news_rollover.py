from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

from app.quant_lab.news import weekly_rollover as rollover


TZ = ZoneInfo("Asia/Tehran")


def test_saturday_rollover_archives_previous_week_and_keeps_history():
    with TemporaryDirectory() as tmp:
        with patch.object(rollover, "DB_PATH", Path(tmp) / "news.sqlite3"):
            first = rollover.sync_weekly_news({
                "status": "available",
                "coverage_complete": True,
                "events": [
                    {"id": "old-1", "currency": "USD", "title": "Prior week CPI",
                     "timestamp": "2026-12-15T12:30:00+03:30", "impact": "high"},
                    {"id": "ignore-1", "currency": "AUD", "title": "Unsupported currency",
                     "timestamp": "2026-12-16T12:30:00+03:30"},
                ],
            }, now=datetime(2026, 12, 18, 12, 0, tzinfo=TZ))
            assert [event["id"] for event in first["events"]] == ["old-1"]
            assert first["week_start"] == "2026-12-12"

            second = rollover.sync_weekly_news({
                "status": "available",
                "coverage_complete": True,
                "events": [
                    {"id": "new-1", "currency": "JPY", "title": "Current week BOJ",
                     "timestamp": "2026-12-21T03:00:00+03:30", "impact": "medium"},
                ],
            }, now=datetime(2026, 12, 19, 0, 5, tzinfo=TZ))
            assert [event["id"] for event in second["events"]] == ["new-1"]
            assert second["week_start"] == "2026-12-19"
            assert second["archived_event_count"] == 1

            # Empty/incomplete refreshes must not erase the current week's cache.
            third = rollover.sync_weekly_news({"status": "unknown", "events": []},
                                               now=datetime(2026, 12, 19, 1, 0, tzinfo=TZ))
            assert [event["id"] for event in third["events"]] == ["new-1"]
            assert third["archived_event_count"] == 1
