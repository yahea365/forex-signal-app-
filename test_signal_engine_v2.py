import unittest
from signal_engine_v2 import analyze


def make_bars(tf_ms, n=150, start=1_700_000_000_000):
    out=[]
    for i in range(n):
        c=1.10 + i*0.00002
        out.append({'ts':start+i*tf_ms,'open':c-0.00001,'high':c+0.00004,
                    'low':c-0.00004,'close':c,'complete':True})
    return out

class SignalEngineV2Tests(unittest.TestCase):
    def test_missing_quote_still_waits_and_reports_market_context(self):
        now=1_700_000_000_000 + 150*900_000 + 1_000
        payload={'symbol':'EURUSD','mode':'SCALP','now_ms':now,
                 'bars':{'M15':make_bars(900_000,150)}}
        result=analyze(payload)
        self.assertEqual(result['status'],'WAIT')
        self.assertIn('market_context',result)
        self.assertIn('macd',result['market_context'])
        self.assertIn('structure',result['market_context'])

    def test_unknown_external_risk_inputs_never_create_signal(self):
        now=1_700_000_000_000 + 150*900_000 + 1_000
        payload={'symbol':'EURUSD','mode':'SCALP','now_ms':now,
                 'quote':{'bid':1.1029,'ask':1.1030,'ts':now},
                 'news_status':'unknown','dxy_trend':'unknown',
                 'bars':{'M15':make_bars(900_000,150)}}
        result=analyze(payload)
        self.assertEqual(result['status'],'WAIT')
        self.assertEqual(result['message'],'فعلاً وارد معامله نشو')

if __name__ == '__main__':
    unittest.main()
