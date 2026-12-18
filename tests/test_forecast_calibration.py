import json
import os
import tempfile
import unittest
from pathlib import Path

from app import forecast_calibration as calibration


class ForecastCalibrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("FX_FORECAST_DB_PATH")
        self.old_app = os.environ.get("FX_APP_DB_PATH")
        isolated_db = str(Path(self.tmp.name) / "calibration.sqlite3")
        os.environ["FX_FORECAST_DB_PATH"] = isolated_db
        os.environ["FX_APP_DB_PATH"] = isolated_db

    def tearDown(self):
        if self.old is None:
            os.environ.pop("FX_FORECAST_DB_PATH", None)
        else:
            os.environ["FX_FORECAST_DB_PATH"] = self.old
        if self.old_app is None:
            os.environ.pop("FX_APP_DB_PATH", None)
        else:
            os.environ["FX_APP_DB_PATH"] = self.old_app
        self.tmp.cleanup()

    def snapshot(self, count=8):
        start = 1_800_000_000_000
        rows = []
        price = 1.10
        for i in range(count):
            # Deterministic oscillation creates both upward and downward outcomes.
            price += (0.0007 if i % 2 else -0.0005)
            rows.append({"ts": start + i * 900_000, "open": price,
                         "high": price + 0.0003, "low": price - 0.0003, "close": price})
        return {"bars": {"EURUSD": {"M15": rows}}}

    def test_records_once_and_resolves_after_horizon(self):
        snapshot = self.snapshot()
        origin = snapshot["bars"]["EURUSD"]["M15"][-1]
        result = {"symbols": {"EURUSD": {"as_of_ms": origin["ts"], "last_close": origin["close"],
            "horizons": {"30m": {"probability_down_pct": 30, "probability_flat_pct": 40,
                                  "probability_up_pct": 30, "state": "SILENCE"}}}}}
        calibration.record_and_resolve("predictive_ai", result, snapshot)
        calibration.record_and_resolve("predictive_ai", result, snapshot)
        with calibration._connect() as con:
            count = con.execute("SELECT COUNT(*) FROM forecast_calibration_ledger").fetchone()[0]
        self.assertEqual(count, 1)

    def test_waits_for_real_future_candle_before_resolving(self):
        snapshot = self.snapshot()
        rows = snapshot["bars"]["EURUSD"]["M15"]
        origin = rows[-1]
        result = {"symbols": {"EURUSD": {"as_of_ms": origin["ts"], "last_close": origin["close"],
            "horizons": {"30m": {"model_probability_down_pct": 30, "model_probability_flat_pct": 40,
                                  "model_probability_up_pct": 30}}}}}
        calibration.record_and_resolve("statistical", result, snapshot)
        with calibration._connect() as con:
            outcome = con.execute("SELECT outcome FROM forecast_calibration_ledger").fetchone()[0]
        self.assertIsNone(outcome)
        # Add two genuine M15 candles beyond the 30-minute forecast horizon.
        for i in (1, 2):
            price = origin["close"] + i * 0.0004
            rows.append({"ts": origin["ts"] + i * 900_000, "open": price,
                         "high": price + 0.0003, "low": price - 0.0003, "close": price})
        calibration.record_and_resolve("statistical", result, snapshot)
        with calibration._connect() as con:
            outcome = con.execute("SELECT outcome FROM forecast_calibration_ledger").fetchone()[0]
        self.assertIn(outcome, (0, 1, 2))

    def test_temperature_scaling_preserves_probability_sum(self):
        p = calibration._softmax_temperature([0.2, 0.3, 0.5], 1.4)
        self.assertAlmostEqual(sum(p), 1.0, places=10)
        self.assertTrue(all(0 <= x <= 1 for x in p))

    def test_metrics_include_proper_scoring_rules(self):
        records = [([0.1, 0.2, 0.7], 2), ([0.6, 0.2, 0.2], 0),
                   ([0.2, 0.6, 0.2], 1)]
        metrics = calibration._metrics(records)
        self.assertIn("brier_score", metrics)
        self.assertIn("log_loss", metrics)
        self.assertIn("ece_pct", metrics)


if __name__ == "__main__":
    unittest.main()
