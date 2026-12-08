import unittest
from signal_engine_v1 import analyze, validate_bars, DataError, TF_MS, dxy_supports_pair_fn

class SignalEngineSafetyTests(unittest.TestCase):
    def setUp(self):
        self.now=2_000_000_000_000
        self.payload={'symbol':'EURUSD','mode':'SCALP','now_ms':self.now,
          'quote':{'bid':1.1000,'ask':1.10005,'ts':self.now-1000},
          'news_status':'clear','dxy_trend':'NEUTRAL','bars':{}}
    def test_dxy_confluence_uses_inverse_pair_relationship(self):
        self.assertTrue(dxy_supports_pair_fn('BUY', 'SELL'))
        self.assertTrue(dxy_supports_pair_fn('SELL', 'BUY'))
        self.assertFalse(dxy_supports_pair_fn('BUY', 'BUY'))
        self.assertFalse(dxy_supports_pair_fn('SELL', 'SELL'))
        self.assertFalse(dxy_supports_pair_fn('BUY', 'NEUTRAL'))

    def test_missing_live_quote_waits(self):
        p=dict(self.payload); p['quote']={}
        self.assertEqual(analyze(p)['status'],'WAIT')
    def test_stale_quote_waits(self):
        p=dict(self.payload); p['quote']=dict(p['quote'],ts=self.now-60_000)
        self.assertEqual(analyze(p)['status'],'WAIT')
    def test_unknown_news_waits(self):
        p=dict(self.payload); p['news_status']='unknown'
        self.assertIn('اخبار',analyze(p)['reason'])
    def test_unknown_dxy_waits(self):
        p=dict(self.payload); p['dxy_trend']='unknown'
        self.assertIn('DXY',analyze(p)['reason'])
    def test_spread_cap_waits(self):
        p=dict(self.payload); p['quote']=dict(p['quote'],ask=1.1010)
        self.assertIn('اسپرد',analyze(p)['reason'])
    def test_invalid_symbol_waits(self):
        p=dict(self.payload); p['symbol']='USDJPY'
        self.assertEqual(analyze(p)['status'],'WAIT')
    def test_unclosed_bars_not_used(self):
        rows=[]
        for i in range(61):
            ts=self.now-(61-i)*TF_MS['M15']
            rows.append({'ts':ts,'open':1.1,'high':1.101,'low':1.099,'close':1.1,'complete':True})
        rows[-1]['complete']=False
        valid=validate_bars(rows,'M15',self.now)
        self.assertEqual(len(valid),60)
    def test_scalp_requires_independent_m5_data(self):
        p=dict(self.payload)
        bars={}
        for tf in ('M15','H1','H4'):
            step=TF_MS[tf]
            bars[tf]=[{'ts':self.now-(61-i)*step,'open':1.1,'high':1.101,
                       'low':1.099,'close':1.1,'complete':True} for i in range(61)]
        # M5 is intentionally absent: it must not be synthesized from M15.
        p['bars']=bars
        result=analyze(p)
        self.assertEqual(result['status'],'WAIT')
        self.assertIn('M5', result['reason'])

    def test_gap_in_recent_history_rejected(self):
        rows=[]
        for i in range(65):
            ts=self.now-(65-i)*TF_MS['M15']
            if i==60: ts+=TF_MS['M15']
            rows.append({'ts':ts,'open':1.1,'high':1.101,'low':1.099,'close':1.1,'complete':True})
        with self.assertRaises(DataError): validate_bars(rows,'M15',self.now)

if __name__=='__main__': unittest.main(verbosity=2)
