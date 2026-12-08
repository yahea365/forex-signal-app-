import unittest
from app.probabilistic_forecast_v1 import _bootstrap, _ewma_vol

class ForecastDriftBoundTests(unittest.TestCase):
    def test_uncalibrated_drift_cannot_dominate_long_horizon(self):
        returns = [0.0002 if i % 2 == 0 else -0.0001 for i in range(300)]
        vol = _ewma_vol(returns)
        steps = 2880
        paths = _bootstrap(returns, drift=0.01, vol=vol, steps=steps, seed=7, n=500)
        mean_path = sum(paths) / len(paths)
        self.assertLessEqual(abs(mean_path), 0.25 * vol * (steps ** 0.5) + 1e-10)

if __name__ == "__main__":
    unittest.main()
