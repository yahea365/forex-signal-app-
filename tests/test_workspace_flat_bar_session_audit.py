import importlib.util
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "workspace_flat_bar_session_audit.py"
SPEC = importlib.util.spec_from_file_location("flat_bar_session_audit", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
NY = ZoneInfo("America/New_York")

def row(value, flat=False):
    ts = int(value.timestamp() * 1000)
    return {"ts": ts, "open": 1.0, "high": 1.0 if flat else 1.2,
            "low": 1.0 if flat else 0.9, "close": 1.0 if flat else 1.1}

class FlatBarSessionAuditTests(unittest.TestCase):
    def test_open_both_sides_flat(self):
        value = datetime(2026, 12, 18, 16, 30, tzinfo=NY)
        self.assertEqual(MODULE.classify_pair(row(value, True), row(value, True)), "OPEN_BOTH_SIDES_FLAT")

    def test_open_bid_only_flat(self):
        value = datetime(2026, 12, 18, 16, 30, tzinfo=NY)
        self.assertEqual(MODULE.classify_pair(row(value, True), row(value, False)), "OPEN_BID_ONLY_FLAT")

    def test_open_ask_only_flat(self):
        value = datetime(2026, 12, 18, 16, 30, tzinfo=NY)
        self.assertEqual(MODULE.classify_pair(row(value, False), row(value, True)), "OPEN_ASK_ONLY_FLAT")

    def test_weekly_closed_both_flat(self):
        value = datetime(2026, 12, 19, 12, 0, tzinfo=NY)
        self.assertEqual(MODULE.classify_pair(row(value, True), row(value, True)), "WEEKLY_CLOSED_BOTH_FLAT")

    def test_weekly_closed_nonflat_is_not_relabelled_as_flat(self):
        value = datetime(2026, 12, 19, 12, 0, tzinfo=NY)
        self.assertEqual(MODULE.classify_pair(row(value, False), row(value, False)), "WEEKLY_CLOSED_NEITHER_FLAT")

    def test_timestamp_mismatch_rejected(self):
        bid = row(datetime(2026, 12, 18, 16, 30, tzinfo=NY), True)
        ask = row(datetime(2026, 12, 18, 16, 45, tzinfo=NY), True)
        with self.assertRaises(ValueError):
            MODULE.classify_pair(bid, ask)

if __name__ == "__main__":
    unittest.main()
