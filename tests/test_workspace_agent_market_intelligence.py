import unittest
from workspace_agent.market_intelligence import build_market_intelligence, _frame_features, _aligned_returns


def candles(n=260, base=1.1, step=0.0001, offset=0):
    rows=[]
    for i in range(n):
        close=base + i*step
        rows.append({"ts":offset+i*900000,"open":close-step/3,"high":close+step,
                     "low":close-step,"close":close,"complete":True})
    return rows


class MarketIntelligenceTests(unittest.TestCase):
    def test_features_are_research_only_and_include_price_action(self):
        rows=candles()
        result=_frame_features(rows)
        self.assertEqual(result["status"],"AVAILABLE")
        self.assertIn("rsi14",result)
        self.assertIn("adx14",result)
        self.assertIn("donchian_20",result)
        self.assertIn("candle_anatomy",result)
        self.assertIn("confirmed_pivot_high_2bar_delay",result)
        self.assertAlmostEqual(result["rsi14"], 100.0)
        self.assertAlmostEqual(result["adx14"], 100.0)
        self.assertGreater(result["atr14"], 0.0)
        self.assertAlmostEqual(result["efficiency_ratio_20"], 1.0)
        self.assertIsNotNone(result["realized_vol_ratio_5_20"])

    def test_cross_asset_correlations_use_common_timestamps(self):
        eur=candles(80,1.1,0.0001)
        gbp=candles(80,1.3,0.0002)
        jpy=candles(80,150.0,-0.01)
        result=build_market_intelligence({
            "EURUSD":{"M15":eur},"GBPUSD":{"M15":gbp},"USDJPY":{"M15":jpy}
        },{})
        cross=next(x for x in result if x["engine_id"]=="MARKET_INTELLIGENCE_CROSS_ASSET" and x["horizon"]=="M15")
        self.assertEqual(cross["facts"]["symbols"],["EURUSD","GBPUSD","USDJPY"])
        self.assertIsNotNone(cross["facts"]["aligned_return_correlation"]["EURUSD"]["GBPUSD"])

    def test_cross_asset_returns_drop_intervals_after_missing_candles(self):
        rows = candles(4)
        rows.pop(2)
        result = _aligned_returns({"EURUSD": rows}, "M15")
        self.assertIn(rows[1]["ts"], result["EURUSD"])
        self.assertNotIn(rows[2]["ts"], result["EURUSD"])

    def test_missing_macro_feeds_are_explicit_not_fabricated(self):
        result=build_market_intelligence({"EURUSD":{"M15":candles()}},{})
        coverage=next(x for x in result if x["engine_id"]=="MARKET_INTELLIGENCE_CONTEXT_COVERAGE")
        self.assertIn("OPTIONS_IMPLIED_VOLATILITY",coverage["facts"]["external_feeds_not_connected"])
        self.assertEqual(coverage["facts"]["dxy_status"],"UNKNOWN_OR_UNAVAILABLE")
        self.assertFalse(coverage["facts"]["execution_enabled"])

    def test_short_history_does_not_invent_indicators(self):
        result=_frame_features(candles(20))
        self.assertEqual(result["status"],"INSUFFICIENT_HISTORY")
        self.assertNotIn("rsi14",result)


if __name__ == "__main__":
    unittest.main()
