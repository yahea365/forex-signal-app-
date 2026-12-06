import unittest
from market_context_v1 import macd_state, market_structure, false_breakout, _cluster_zones


def trend_rows(n=160, slope=0.001):
    rows=[]
    for i in range(n):
        c=1.1+i*slope
        rows.append({'open':c-slope/4,'high':c+slope/2,'low':c-slope/2,'close':c})
    return rows

class MarketContextTests(unittest.TestCase):
    def test_macd_detects_accelerating_rise(self):
        rows=[]
        for i in range(160):
            c=1.1+(i*i)*1e-7
            rows.append({'open':c-1e-5,'high':c+4e-5,'low':c-4e-5,'close':c})
        self.assertEqual(macd_state(rows)['state'], 'BUY')

    def test_structure_returns_schema(self):
        out=market_structure(trend_rows())
        self.assertIn(out['state'], ('BULLISH','BEARISH','RANGE','UNKNOWN'))
        self.assertIn('support', out)
        self.assertIn('resistance', out)
        self.assertIn('support_zones', out)
        self.assertIn('resistance_zones', out)

    def test_support_resistance_pivots_are_clustered_into_atr_zones(self):
        zones = _cluster_zones([(10, 1.10000), (25, 1.10008), (40, 1.10004)],
                               atr=0.001, side='support', close=1.101)
        self.assertEqual(len(zones), 1)
        self.assertEqual(zones[0]['touches'], 3)
        self.assertEqual(zones[0]['strength'], 'STRONG')
        self.assertLess(zones[0]['lower'], zones[0]['mid'])
        self.assertGreater(zones[0]['upper'], zones[0]['mid'])

    def test_resistance_pivots_are_clustered_and_filtered_by_price(self):
        zones = _cluster_zones([(10, 1.1020), (25, 1.10208)],
                               atr=0.001, side='resistance', close=1.101)
        self.assertEqual(len(zones), 1)
        self.assertEqual(zones[0]['touches'], 2)
        self.assertEqual(zones[0]['strength'], 'MODERATE')

    def test_support_zone_excludes_levels_materially_above_price(self):
        zones = _cluster_zones([(10, 1.1050)], atr=0.001, side='support', close=1.1000)
        self.assertEqual(zones, [])

    def test_false_breakout_up(self):
        rows=[]
        for i in range(30):
            c=1.1+(i%3)*0.0001
            rows.append({'open':c,'high':c+0.0002,'low':c-0.0002,'close':c})
        rows.append({'open':1.1001,'high':1.1020,'low':1.0999,'close':1.1000})
        out=false_breakout(rows)
        self.assertTrue(out['detected'])
        self.assertEqual(out['direction'], 'UP')

    def test_no_false_breakout_in_flat_range(self):
        self.assertFalse(false_breakout(trend_rows())['detected'])

if __name__ == '__main__':
    unittest.main()
