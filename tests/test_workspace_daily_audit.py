import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from workspace_agent.daily_audit import build_daily_audit


class DailyAuditTests(unittest.TestCase):
    def test_groups_by_family_and_keeps_proxy_outcome_distinct(self):
        day = "2026-12-18"
        ts = int(datetime(2026, 12, 18, 12, 0, tzinfo=ZoneInfo("Europe/Berlin")).timestamp() * 1000)
        result = build_daily_audit([
            {"signal_id": "s1", "signal_created_ms": ts, "horizon": "SCALP",
             "status": "TP1_REACHED", "highest_target_reached": 1,
             "execution_result_confirmed": False, "method": "CLOSED_OHLC_PROXY"},
            {"signal_id": "s2", "signal_created_ms": ts, "horizon": "SWING",
             "status": "STOP_LOSS", "execution_result_confirmed": False},
        ], day=day)
        self.assertEqual(result["signals_audited"], 2)
        self.assertEqual(result["family_reports"]["SCALP"]["target_reached_count"], 1)
        self.assertEqual(result["family_reports"]["SWING"]["stop_loss_count"], 1)
        self.assertEqual(result["family_reports"]["SCALP"]["evidence_warning"], "OHLC_PROXY_NOT_BROKER_EXECUTION")

    def test_excludes_other_local_day_and_missing_timestamp(self):
        ts = int(datetime(2026, 12, 17, 23, 30, tzinfo=ZoneInfo("Europe/Berlin")).timestamp() * 1000)
        result = build_daily_audit([
            {"signal_id": "old", "signal_created_ms": ts, "horizon": "SCALP", "status": "TP1_REACHED"},
            {"signal_id": "missing", "horizon": "SCALP", "status": "STOP_LOSS"},
        ], day="2026-12-18")
        self.assertEqual(result["signals_audited"], 0)
        self.assertEqual(result["excluded_missing_or_out_of_day_timestamp"], 2)

    def test_ambiguous_and_data_gaps_generate_research_proposals(self):
        ts = int(datetime(2026, 12, 18, 12, 0, tzinfo=ZoneInfo("Europe/Berlin")).timestamp() * 1000)
        result = build_daily_audit([
            {"signal_id": "amb", "signal_created_ms": ts, "horizon": "FUTURE_TURNING_POINT",
             "status": "AMBIGUOUS_SAME_CANDLE"},
            {"signal_id": "unv", "signal_created_ms": ts, "horizon": "FUTURE_TURNING_POINT",
             "status": "UNVERIFIED_MISSING_OR_INVALID_SIGNAL_TIMESTAMP"},
        ], day="2026-12-18")
        codes = {item["proposal"] for item in result["proposals"]}
        self.assertIn("IMPROVE_INTRABAR_ORDER_RESOLUTION", codes)
        self.assertIn("IMPROVE_OUTCOME_DATA_COVERAGE", codes)
        self.assertFalse(result["automatic_live_strategy_change_allowed"])

    def test_audit_reports_dst_aware_session_breakdown(self):
        ts = int(datetime(2026, 12, 18, 14, 0, tzinfo=ZoneInfo("UTC")).timestamp() * 1000)
        result = build_daily_audit([
            {"signal_id": "overlap", "signal_created_ms": ts, "horizon": "SCALP", "status": "TP1_REACHED"}
        ], day="2026-12-18")
        self.assertIn("LONDON_NEW_YORK_OVERLAP", result["session_reports"])
        self.assertIn("SCALP|LONDON_NEW_YORK_OVERLAP", result["family_session_reports"])
        self.assertTrue(result["session_classification"].startswith("APPROXIMATE"))

    def test_duplicate_signal_id_counted_once(self):
        ts = int(datetime(2026, 12, 18, 12, 0, tzinfo=ZoneInfo("Europe/Berlin")).timestamp() * 1000)
        item = {"signal_id": "same", "signal_created_ms": ts, "horizon": "SCALP", "status": "TP1_REACHED"}
        result = build_daily_audit([item, item], day="2026-12-18")
        self.assertEqual(result["signals_audited"], 1)

    def test_unknown_family_not_misclassified_into_known_family(self):
        ts = int(datetime(2026, 12, 18, 12, 0, tzinfo=ZoneInfo("Europe/Berlin")).timestamp() * 1000)
        result = build_daily_audit([
            {"signal_id": "x", "signal_created_ms": ts, "horizon": "MISC", "status": "OPEN"}
        ], day="2026-12-18")
        self.assertEqual(result["signals_audited"], 0)
        self.assertEqual(result["excluded_missing_or_out_of_day_timestamp"], 1)


if __name__ == "__main__":
    unittest.main()
