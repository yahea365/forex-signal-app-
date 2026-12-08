import unittest
from app.elia_ai_engine_v3 import Signal, predictive_brain

class SignalQualityV2Tests(unittest.TestCase):
    def signal(self, engine, direction="BUY"):
        return Signal("EURUSD", engine, direction, 1.1, 1.09, [1.12], 60, 3.0,
                      "test", None, [], "invalid", "alternative", 0.2)

    def test_single_engine_never_reports_100_percent_agreement(self):
        r = predictive_brain([self.signal("SCALP")])
        self.assertEqual(r["direction"], "WAIT")
        self.assertEqual(r["agreement"], 0.0)
        self.assertEqual(r["raw_agreement"], 1.0)
        self.assertEqual(r["active_engine_count"], 1)
        self.assertIn("فقط یک موتور", r["label"])

    def test_two_aligned_engines_can_form_consensus(self):
        r = predictive_brain([self.signal("SCALP"), self.signal("SWING")])
        self.assertEqual(r["direction"], "BUY")
        self.assertEqual(r["agreement"], 1.0)
        self.assertEqual(r["active_engine_count"], 2)

    def test_conflicting_engines_wait(self):
        r = predictive_brain([self.signal("SCALP", "BUY"), self.signal("SWING", "SELL")])
        self.assertEqual(r["direction"], "WAIT")
        self.assertEqual(r["agreement"], 0.5)

if __name__ == "__main__":
    unittest.main()
