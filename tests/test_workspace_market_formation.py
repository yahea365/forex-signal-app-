import unittest
from workspace_agent.market_formation import (
    bar_features, forward_outcome, family_horizon_bars, validate_bars, research_hypotheses,
)


def make_bars(n=100, start=1.1000, step_ms=300000):
    rows=[]
    for i in range(n):
        close=start + i*0.0001
        rows.append({"timestamp":1700000000000+i*step_ms,"open":close-0.00002,
                     "high":close+0.00008,"low":close-0.00008,"close":close,
                     "volume":100+i})
    return rows


class MarketFormationTests(unittest.TestCase):
    def test_features_use_only_closed_history(self):
        bars=make_bars()
        first=bar_features(bars,60,20)
        changed=[dict(x) for x in bars]
        for i in range(61,len(changed)):
            changed[i]["close"] *= 1.1
            changed[i]["high"] *= 1.1
        second=bar_features(changed,60,20)
        self.assertEqual(first,second)
        self.assertEqual(first["evidence_class"],"PRICE_DERIVED_PROXY")
        self.assertFalse(first["global_fx_order_flow_available"])

    def test_missing_history_fails_closed(self):
        self.assertEqual(bar_features(make_bars(),20,20)["status"],"INSUFFICIENT_HISTORY")

    def test_invalid_ohlc_rejected(self):
        bars=make_bars()
        bars[10]["high"]=bars[10]["low"]-0.01
        with self.assertRaises(ValueError):
            validate_bars(bars)

    def test_duplicate_and_out_of_order_timestamps_rejected(self):
        bars=make_bars()
        bars[20]["timestamp"]=bars[19]["timestamp"]
        with self.assertRaises(ValueError):
            validate_bars(bars)

    def test_gaps_rejected_when_contiguity_required(self):
        bars=make_bars()
        bars[30]["timestamp"] += 600000
        with self.assertRaises(ValueError):
            validate_bars(bars,require_contiguous_ms=300000)

    def test_forward_label_is_separate_and_horizon_checked(self):
        bars=make_bars()
        result=forward_outcome(bars,50,10)
        self.assertEqual(result["status"],"AVAILABLE")
        self.assertEqual(result["horizon"],10)
        self.assertGreater(result["forward_return"],0)
        self.assertEqual(forward_outcome(bars,95,10)["status"],"INSUFFICIENT_FORWARD_DATA")

    def test_family_horizons_are_research_labels(self):
        self.assertEqual(family_horizon_bars("SCALP","M5"),6)
        self.assertEqual(family_horizon_bars("SWING","H1"),8)
        self.assertEqual(family_horizon_bars("MULTI_DAY","D1"),5)
        self.assertIsNone(family_horizon_bars("UNKNOWN","M5"))

    def test_hypotheses_are_unvalidated(self):
        hypotheses=research_hypotheses()
        self.assertGreaterEqual(len(hypotheses),4)
        self.assertTrue(all(x["status"]=="PROPOSED_NOT_TESTED" for x in hypotheses))


if __name__=="__main__":
    unittest.main()
