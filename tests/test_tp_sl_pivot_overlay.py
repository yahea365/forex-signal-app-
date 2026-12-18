import unittest
from app.quant_lab.tp_sl_pivot_overlay import calculate_levels


def bars(n=100, start=1.1000):
    out=[]
    for i in range(n):
        c=start + (0.0002 if i%10<6 else -0.00015)
        o=start
        out.append({"ts":i*900000,"open":o,"high":max(o,c)+0.00012,
                    "low":min(o,c)-0.00012,"close":c})
        start=c
    return out


class PivotOverlayTests(unittest.TestCase):
    def signal(self, side="BUY"):
        return {"status":"SIGNAL","side":side,"entry":bars()[-1]["close"],
                "stop_loss":0.999,"take_profits":[1.101,1.102,1.103],
                "signal_id":"stable-id"}

    def test_wait_is_never_modified(self):
        x={"status":"WAIT","message":"wait"}
        self.assertEqual(calculate_levels(x,bars(),symbol="EURUSD",mode="SCALP"),x)

    def test_signal_direction_and_identity_are_preserved(self):
        original=self.signal()
        result=calculate_levels(original,bars(),symbol="EURUSD",mode="SCALP",
                                spread_pips=0.8,commission_pips=0.7,slippage_pips=0.2)
        self.assertEqual(result["status"],original["status"])
        self.assertEqual(result["side"],original["side"])
        self.assertEqual(result["signal_id"],original["signal_id"])
        self.assertEqual(result["tp_sl_overlay"]["direction_and_entry_unchanged"],True)

    def test_cost_hurdle_increases_target_distance(self):
        free=calculate_levels(self.signal(),bars(),symbol="EURUSD",mode="SCALP")
        charged=calculate_levels(self.signal(),bars(),symbol="EURUSD",mode="SCALP",
                                 spread_pips=1.0,commission_pips=1.0,slippage_pips=1.0)
        self.assertGreater(charged["take_profits"][0]-free["entry"],free["take_profits"][0]-free["entry"])

    def test_insufficient_data_keeps_original_levels(self):
        s=self.signal()
        result=calculate_levels(s,bars(10),symbol="EURUSD",mode="SCALP")
        self.assertEqual(result["stop_loss"],s["stop_loss"])
        self.assertEqual(result["take_profits"],s["take_profits"])
        self.assertEqual(result["tp_sl_overlay"]["status"],"UNCHANGED_INSUFFICIENT_CLOSED_BARS")

    def test_sell_stop_is_above_entry_and_targets_below(self):
        result=calculate_levels(self.signal("SELL"),bars(),symbol="EURUSD",mode="SWING")
        self.assertGreater(result["stop_loss"],result["entry"])
        self.assertTrue(all(x<result["entry"] for x in result["take_profits"]))


if __name__ == "__main__":
    unittest.main()
