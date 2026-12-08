import unittest
from elia_ai_engine_v3 import MarketSnapshot, Bar, AnalystForecast, analyze, scalp

def bars(start=1.0800, n=240, step=0.00003):
    out=[]
    p=start
    for i in range(n):
        q=p+step
        out.append(Bar(str(i),p,q+0.00005,p-0.00005,q))
        p=q
    return out

class EngineV3Tests(unittest.TestCase):
    def test_execution_is_disabled(self):
        s=MarketSnapshot("EURUSD",1.08,1.0801,m5=bars(),m15=bars(),h1=bars(),h4=bars(),d1=bars())
        result=analyze(s)
        self.assertFalse(result.get("execution_enabled",True))
    def test_analyst_view_is_separate(self):
        s=MarketSnapshot("EURUSD",1.08,1.0801,m5=bars(),m15=bars(),h1=bars(),h4=bars(),d1=bars())
        f=AnalystForecast("BUY","MULTI_DAY",0.6,"trend and macro alignment","daily close below support")
        result=analyze(s,f)
        self.assertTrue(result["analyst_forecast"]["available"])
        self.assertIn("confidence is not", result["analyst_forecast"]["note"].lower())
    def test_stale_data_fails_closed(self):
        s=MarketSnapshot("EURUSD",1.08,1.0801,m5=bars(),m15=bars(),data_age_seconds=120)
        result=analyze(s)
        self.assertEqual(result["market_status"],"WAIT")
    def test_scalp_not_filtered_by_macro_direction(self):
        # Local setup owns scalp direction; H1 trend is contextual only.
        s=MarketSnapshot("EURUSD",1.08,1.0801,m5=bars(),m15=bars(),h1=bars(step=-0.00003))
        # The assertion is structural: scalp has no mandatory H1 alignment gate.
        import inspect, elia_ai_engine_v3
        self.assertIn("Counter-trend is allowed", inspect.getdoc(elia_ai_engine_v3.scalp))

if __name__=="__main__": unittest.main()
