import unittest
from app.forecast_recommendations import statistical_recommendation

class StatisticalRecommendationCalibrationTests(unittest.TestCase):
    def forecast(self, **extra):
        value={"model_probability_up_pct":95.0,"model_probability_down_pct":2.0,
               "model_probability_flat_pct":3.0,"model_quality_score":80.0,
               "regime":"TREND"}
        value.update(extra)
        return value

    def test_uncalibrated_extreme_probability_stays_wait(self):
        r=statistical_recommendation(self.forecast(calibration="COLLECTING",calibration_samples=0))
        self.assertEqual(r["action"],"WAIT")
        self.assertIn("کالیبراسیون",r["reason"])

    def test_calibrated_reliable_forecast_can_receive_research_bias(self):
        r=statistical_recommendation(self.forecast(
            calibration="CALIBRATED",calibration_samples=150,
            calibration_metrics={"ece_pct":6.0,"brier_score":0.19}))
        self.assertEqual(r["action"],"BUY")

    def test_poor_calibration_stays_wait(self):
        r=statistical_recommendation(self.forecast(
            calibration="CALIBRATED",calibration_samples=150,
            calibration_metrics={"ece_pct":14.0,"brier_score":0.19}))
        self.assertEqual(r["action"],"WAIT")

if __name__ == "__main__":
    unittest.main()
