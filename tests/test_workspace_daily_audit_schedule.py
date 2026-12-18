import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from workspace_agent.daily_audit_schedule import due_audit_day


class DailyAuditScheduleTests(unittest.TestCase):
    def test_not_due_before_2230_local(self):
        now = datetime(2026, 12, 18, 22, 29, tzinfo=ZoneInfo("Europe/Berlin"))
        self.assertIsNone(due_audit_day(now))

    def test_due_at_or_after_2230_local(self):
        now = datetime(2026, 12, 18, 22, 30, tzinfo=ZoneInfo("Europe/Berlin"))
        self.assertEqual(due_audit_day(now), "2026-12-18")

    def test_utc_timestamp_converts_to_local_date_across_timezone(self):
        now = datetime(2026, 12, 18, 21, 30, tzinfo=timezone.utc)
        self.assertEqual(due_audit_day(now), "2026-12-18")

    def test_catches_up_yesterday_if_worker_was_offline(self):
        now = datetime(2026, 12, 19, 8, 0, tzinfo=ZoneInfo("Europe/Berlin"))
        self.assertEqual(due_audit_day(now, completed_days=set()), "2026-12-18")

    def test_after_catchup_current_day_waits_for_2230(self):
        now = datetime(2026, 12, 19, 23, 0, tzinfo=ZoneInfo("Europe/Berlin"))
        self.assertEqual(due_audit_day(now, completed_days={"2026-12-18"}), "2026-12-19")

    def test_daylight_saving_is_handled_by_iana_timezone(self):
        summer = datetime(2026, 7, 18, 20, 30, tzinfo=timezone.utc)
        self.assertEqual(due_audit_day(summer), "2026-07-18")


if __name__ == "__main__":
    unittest.main()
