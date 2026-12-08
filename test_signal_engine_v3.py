import unittest
from unittest.mock import patch

import signal_engine_v3 as engine

def make_bars(tf_ms, n=150, start=1_700_000_000_000):
    rows = []
    for i in range(n):
        close = 1.10 + i * 0.00002
        rows.append({
            "ts": start + i * tf_ms, "open": close - 0.00001,
            "high": close + 0.00004, "low": close - 0.00004,
            "close": close, "complete": True,
        })
    return rows

BASE_SIGNAL = {
    "status": "SIGNAL", "symbol": "EURUSD", "mode": "SCALP", "side": "BUY",
    "entry": 1.1030, "stop_loss": 1.1015,
    "take_profits": [1.1045, 1.1060, 1.1075], "score": 82,
    "indicators": {"ATR": 0.0010, "RSI": 55, "ADX": 24},
    "trends": {"H1": "BUY", "H4": "BUY", "D1": "NEUTRAL"},
    "market_context": {"pullback": {"status": "CONFIRMED"}},
}

class SignalEngineV3Tests(unittest.TestCase):
    def payload(self, mode="SCALP"):
        now = 1_700_000_000_000 + 151 * 900_000
        return {
            "symbol": "EURUSD", "mode": mode, "now_ms": now,
            "quote": {"bid": 1.1029, "ask": 1.1030, "ts": now},
            "dxy_trend": "SELL", "news_status": "clear",
            "bars": {
                "M15": make_bars(900_000, 150, start=now - 150 * 900_000),
                "H1": make_bars(3_600_000, 150, start=now - 150 * 3_600_000),
            },
        }

    def run_with_base(self, base=None, payload=None):
        with patch.object(engine.signal_engine_v2, "analyze", return_value=base or dict(BASE_SIGNAL)):
            return engine.analyze(payload or self.payload())

    def test_v3_keeps_probability_unset_until_calibrated(self):
        result = self.run_with_base()
        self.assertIn(result["status"], ("SIGNAL", "WAIT"))
        self.assertEqual(result["forecast_v3"]["calibration_status"], "NOT_CALIBRATED")
        self.assertTrue(all(x["probability"] is None for x in result["forecast_v3"]["scenarios"]))
        self.assertIn("TECHNICAL_CONFLUENCE_NOT_WIN_PROBABILITY",
                      result["market_context_v3"]["score_components"]["label"])

    def test_dxy_opposition_is_scored_separately(self):
        result = self.run_with_base()
        self.assertEqual(result["market_context_v3"]["score_components"]["penalties"]["dxy_opposition"], 0)
        p = self.payload()
        p["dxy_trend"] = "BUY"
        result2 = self.run_with_base(payload=p)
        self.assertEqual(result2["market_context_v3"]["score_components"]["penalties"]["dxy_opposition"], 8)

    def test_missing_bars_fails_closed(self):
        p = self.payload()
        p["bars"] = {}
        with patch.object(engine.signal_engine_v2, "analyze", return_value=dict(BASE_SIGNAL)):
            result = engine.analyze(p)
        self.assertEqual(result["status"], "WAIT")
        self.assertEqual(result["strategy_version"], "signal-engine-v3.0")

    def test_v2_wait_is_not_promoted_to_v3_signal(self):
        result = self.run_with_base(base={"status": "WAIT", "message": "فعلاً وارد معامله نشو", "reason": "base wait"})
        self.assertEqual(result["status"], "WAIT")
        self.assertEqual(result["comparison_status"], "V3_WAIT")

    def test_no_order_execution_flag(self):
        result = self.run_with_base()
        self.assertFalse(result["execution_enabled"])

if __name__ == "__main__":
    unittest.main()
