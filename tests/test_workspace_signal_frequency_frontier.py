import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import workspace_signal_frequency_frontier as frontier


class SignalFrequencyFrontierTests(unittest.TestCase):
    def test_daily_counts_use_confirmed_nonzero_signals(self):
        pairs = [
            ({"ts": 1797552000000}, {}),
            ({"ts": 1797552900000}, {}),
            ({"ts": 1797638400000}, {}),
        ]
        self.assertEqual(frontier.daily_signal_counts(pairs, [1, 0, -1]),
                         {"2026-12-18": 1, "2026-12-19": 1})

    def test_frequency_summary_reports_target_share_without_forcing_quota(self):
        result = frontier.summarize_frequency({"d1": 15, "d2": 22, "d3": 18}, "SCALP")
        self.assertAlmostEqual(result["target_day_share"], 2 / 3)
        self.assertEqual(result["target_range"], [15, 20])

    def test_turning_point_is_event_driven_not_quota(self):
        result = frontier.summarize_frequency({"d1": 1, "d2": 0}, "FUTURE_TURNING_POINT")
        self.assertIsNone(result["target_day_share"])
        self.assertEqual(result["target_range"], [0, 0])

    def test_empty_days_are_explicit(self):
        result = frontier.summarize_frequency({}, "SWING")
        self.assertEqual(result["observed_days"], 0)
        self.assertEqual(result["target_day_share"], 0.0)


if __name__ == "__main__":
    unittest.main()
