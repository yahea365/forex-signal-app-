import unittest
from app.quant_lab.tp_sl_comparison_backtest import simulate, compare


def bars():
    rows=[]
    for i in range(5):
        rows.append({"ts":i*900000,"b_open":1.1000,"b_high":1.1020,"b_low":1.0980,"b_close":1.1000,
                     "a_open":1.1001,"a_high":1.1021,"a_low":1.0981,"a_close":1.1001})
    return rows


class TP_SL_ComparisonTests(unittest.TestCase):
    def signal(self):
        return [{"entry_i":0,"side":"BUY","baseline_stop":1.0990,"baseline_targets":[1.1010],
                 "overlay_stop":1.0985,"overlay_targets":[1.1015,1.1020]}]

    def test_baseline_and_overlay_use_same_entry_set(self):
        result=compare(bars(),self.signal(),pip_size=0.0001)
        self.assertEqual(result["entry_signal_count"],1)
        self.assertEqual(result["baseline"]["trades"],1)
        self.assertEqual(result["overlay"]["trades"],1)

    def test_transaction_costs_reduce_net_pips(self):
        free=simulate(bars(),self.signal(),version="baseline",pip_size=0.0001)
        charged=simulate(bars(),self.signal(),version="baseline",pip_size=0.0001,
                         commission_pips=1.0,slippage_pips=0.5)
        self.assertAlmostEqual(free["trades"][0]["net_pips"]-charged["trades"][0]["net_pips"],1.5)

    def test_same_bar_sl_tp_is_marked_ambiguous_and_sl_first(self):
        result=simulate(bars(),self.signal(),version="baseline",pip_size=0.0001)
        self.assertEqual(result["trades"][0]["exit_reason"],"SL_FIRST_AMBIGUOUS")

    def test_invalid_signal_is_counted_skipped_not_filtered_from_generation(self):
        result=simulate(bars(),[{"entry_i":999,"side":"BUY"}],version="baseline",pip_size=0.0001)
        self.assertEqual(result["skipped"],1)
        self.assertEqual(result["metrics"]["trades"],0)


if __name__=="__main__":
    unittest.main()
