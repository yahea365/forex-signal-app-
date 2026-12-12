import unittest
from bid_ask_backtest_v1 import load_pair, run_bidask, ROOT, FILES

class BidAskBacktestTests(unittest.TestCase):
    def test_historical_bid_ask_timestamps_match_and_ask_not_below_bid(self):
        for symbol, (bid_name, ask_name) in FILES.items():
            rows = load_pair(bid_name, ask_name)
            self.assertEqual(len(rows), 59352)
            for row in rows[::997]:
                for field in ('open','high','low','close'):
                    self.assertGreaterEqual(row[f'a_{field}'], row[f'b_{field}'])

    def test_no_signals_produces_no_trades(self):
        self.assertEqual(run_bidask([], [], 'SCALP', 0, 0), [])

    def test_gap_closes_at_previous_executable_close_when_enabled(self):
        rows=[]
        for ts, close in ((0,1.1000),(900000,1.1002),(2700000,1.1003)):
            row={'ts':ts}
            for side in ('b','a'):
                offset=0.0001 if side=='a' else 0.0
                row.update({f'{side}_open':1.1000+offset,
                            f'{side}_high':1.10015+offset,
                            f'{side}_low':1.10005+offset,
                            f'{side}_close':close+offset})
            rows.append(row)
        sig=[{'strategy':'SCALP','entry_i':1,'i':0,'side':'BUY','atr':0.0001}]
        trades=run_bidask(rows,sig,'SCALP',0,3,reject_gap_crossing=True)
        assert len(trades)==1
        assert trades[0]['reason']=='DATA_GAP'

    def test_entry_stop_does_not_prevent_exit_data_after_fold_boundary(self):
        rows=[]
        for i in range(5):
            row={'ts':i*900000}
            for side in ('b','a'):
                offset=0.0001 if side=='a' else 0.0
                row.update({f'{side}_open':1.1000+offset,
                            f'{side}_high':1.1002+offset,
                            f'{side}_low':1.0998+offset,
                            f'{side}_close':1.1000+offset})
            rows.append(row)
        sig=[{'strategy':'SCALP','entry_i':1,'i':0,'side':'BUY','atr':0.0001},
             {'strategy':'SCALP','entry_i':2,'i':1,'side':'BUY','atr':0.0001}]
        trades=run_bidask(rows,sig,'SCALP',0,5,entry_stop=2)
        assert len(trades)==1

if __name__ == '__main__':
    unittest.main()

class BidAskMetadataAndCostTests(unittest.TestCase):
    def _rows(self):
        rows=[]
        for i in range(4):
            row={'ts':i*900000}
            # Quiet bars: a BUY enters at ask 1.1001 and exits at bid close 1.1003.
            row.update({'b_open':1.1002,'b_high':1.1005,'b_low':1.1001,'b_close':1.1003,
                        'a_open':1.1003,'a_high':1.1006,'a_low':1.1002,'a_close':1.1004})
            rows.append(row)
        return rows

    def test_trade_metadata_and_hypothetical_cost_are_applied(self):
        rows=self._rows()
        sig=[{'strategy':'SCALP','entry_i':0,'i':0,'side':'BUY','atr':0.0001}]
        free=run_bidask(rows,sig,'SCALP',0,4,extra_cost_pips=0)
        charged=run_bidask(rows,sig,'SCALP',0,4,extra_cost_pips=0.5)
        self.assertEqual(free[0]['entry_i'],0)
        self.assertEqual(free[0]['entry_ts'],0)
        self.assertEqual(free[0]['side'],'BUY')
        self.assertAlmostEqual(free[0]['net']-charged[0]['net'],0.5)
        self.assertEqual(charged[0]['extra_cost_pips'],0.5)

    def test_usdjpy_backtest_uses_jpy_pip_size(self):
        rows = []
        for i in range(4):
            rows.append({
                'ts': i * 900000,
                'b_open': 150.10, 'b_high': 150.20, 'b_low': 150.10, 'b_close': 150.15,
                'a_open': 150.11, 'a_high': 150.21, 'a_low': 150.11, 'a_close': 150.16,
            })
        signals = [{'strategy': 'SCALP', 'entry_i': 0, 'i': 0, 'side': 'BUY', 'atr': 0.01}]
        trades = run_bidask(rows, signals, 'SCALP', 0, 4, pip_size=0.01)
        self.assertEqual(len(trades), 1)
        self.assertAlmostEqual(trades[0]['net'], 3.0)

    def test_invalid_pip_size_is_rejected(self):
        with self.assertRaises(ValueError):
            run_bidask([], [], 'SCALP', 0, 0, pip_size=0)


    def test_negative_extra_cost_is_rejected(self):
        with self.assertRaises(ValueError):
            run_bidask([],[],'SCALP',0,0,extra_cost_pips=-0.1)
