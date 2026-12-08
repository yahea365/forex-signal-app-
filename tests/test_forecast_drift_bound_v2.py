import unittest
from app.probabilistic_forecast_v1 import _bounded_horizon_drift, _ewma_vol

class ForecastDriftBoundTests(unittest.TestCase):
    def test_uncalibrated_drift_is_capped_at_quarter_sigma(self):
        returns = [0.0002 if i % 2 == 0 else -0.0001 for i in range(300)]
        vol = _ewma_vol(returns)
        steps = 2880
        bounded = _bounded_horizon_drift(0.01, vol, steps)
        self.assertAlmostEqual(abs(bounded) * (steps ** 0.5), 0.25 * vol, places=14)

    def test_negative_drift_is_bounded_symmetrically(self):
        vol = 0.001
        steps = 96
        bounded = _bounded_horizon_drift(-0.02, vol, steps)
        self.assertAlmostEqual(bounded, -0.25 * vol / (steps ** 0.5), places=14)

if __name__ == "__main__":
    unittest.main()
