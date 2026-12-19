import unittest
from scripts.workspace_market_formation_lab import synchronized_mid, aggregate_complete, analyze_family


def rows(n=20, start=1.1, step=60000):
    output=[]
    for i in range(n):
        close=start+i*0.0001
        output.append({"timestamp":1700000000000+i*step,"open":close-0.00002,
                      "high":close+0.00008,"low":close-0.00008,"close":close})
    return output


class MarketFormationLabTests(unittest.TestCase):
    def test_mid_bars_require_exact_bid_ask_timestamp_overlap_and_pair_pip(self):
        bid=rows(3)
        ask=rows(3,start=1.1002)
        ask[1]["timestamp"]+=60000
        mid=synchronized_mid(bid,ask,0.0001)
        self.assertEqual(len(mid),2)
        self.assertAlmostEqual(mid[0]["spread_pips"],2.0)
        self.assertEqual(mid[0]["timestamp"],bid[0]["timestamp"])

    def test_complete_aggregation_drops_incomplete_and_gapped_buckets(self):
        data=rows(10,start=1.1)
        data[4]["timestamp"]+=60000
        data.pop(4)
        aggregated=aggregate_complete(data,5,0.0001)
        self.assertEqual(len(aggregated),1)
        self.assertEqual(aggregated[0]["timestamp"],data[5]["timestamp"]//300000*300000)

    def test_event_study_reports_only_research_metrics(self):
        bars=[]
        price=1.1
        for i in range(220):
            price += 0.00005 if i%5<3 else -0.00002
            bars.append({"timestamp":1700000000000+i*300000,"open":price-0.00002,
                         "high":price+0.00008,"low":price-0.00008,"close":price,
                         "spread_pips":1.1})
        result=analyze_family("eurusd",bars,"SCALP","M5",6)
        self.assertGreater(result["samples"],0)
        self.assertEqual(result["status"],"EVENT_STUDY_ONLY")
        self.assertTrue(result["no_strategy_approved"])
        self.assertFalse(result["holdout_used"])
        self.assertNotIn("win_rate",result)


if __name__=="__main__":
    unittest.main()
