import unittest
from signal_engine_v2 import analyze, swing_risk_monitor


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



    def test_swing_monitor_fails_closed_without_valid_closed_candles(self):
        now = 1_700_000_000_000
        result = {"symbols": {"EURUSD": {"SWING": {"status": "SIGNAL", "side": "BUY"}}}}
        self.assertEqual(swing_risk_monitor({}, result, now_ms=now), [])

    def test_swing_monitor_does_not_suggest_add_size_on_exhausted_trend(self):
        now = 1_700_000_000_000
        bars = {}
        for tf, duration in (("H1", 3_600_000), ("H4", 14_400_000), ("D1", 86_400_000)):
            bars[tf] = make_bars(duration, 150, start=now - 150 * duration)
        snapshot = {"bars": {"EURUSD": bars}}
        result = {"symbols": {"EURUSD": {"SWING": {"status": "SIGNAL", "side": "BUY"}}}}
        alerts = swing_risk_monitor(snapshot, result, now_ms=now + 1_000)
        self.assertFalse(any(x["type"] == "STRONG_TREND_SIZE_REVIEW" for x in alerts))

if __name__ == '__main__':
    unittest.main()
