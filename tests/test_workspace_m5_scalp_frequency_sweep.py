import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from workspace_m5_scalp_frequency_sweep import daily_signal_frequency


class M5ScalpFrequencyTests(unittest.TestCase):
    def test_frequency_counts_observed_days_without_candidates(self):
        day1 = 1793664000000
        pairs = [({"ts": day1 + i * 300000}, {}) for i in range(17)]
        pairs += [({"ts": day1 + 86400000}, {})]
        signals = [1] * 16 + [0, 0]
        result = daily_signal_frequency(pairs, signals)
        self.assertEqual(result["observed_utc_days"], 2)
        self.assertEqual(result["candidate_bars"], 16)
        self.assertEqual(result["days_with_15_to_20_candidates"], 1)
        self.assertEqual(result["mean_candidates_per_observed_day"], 8.0)
        self.assertEqual(result["daily_candidate_counts"][list(result["daily_candidate_counts"])[1]], 0)


if __name__ == "__main__":
    unittest.main()
