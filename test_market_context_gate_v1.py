import unittest
from market_context_gate_v1 import validate_dxy_context, evaluate_news_context

NOW = 2_000_000_000_000

class MarketContextGateTests(unittest.TestCase):
    def valid_dxy(self):
        return {"trend":"BUY", "value":104.25, "timeframe":"H1", "method":"EMA20/EMA50",
                "ts":NOW-1000, "source":"TEST_DXY"}

    def valid_news(self):
        return {"status":"clear", "source":"TEST_CALENDAR", "checked_at":NOW-1000, "coverage_complete":True,
                "truncated":False, "coverage_start_ms":NOW-20*60_000,
                "coverage_end_ms":NOW+8*60*60_000, "events":[]}

    def test_valid_dxy_passes(self):
        self.assertTrue(validate_dxy_context(self.valid_dxy(), NOW)[0])

    def test_missing_dxy_value_fails(self):
        d=self.valid_dxy(); d.pop('value')
        self.assertFalse(validate_dxy_context(d, NOW)[0])

    def test_stale_dxy_fails(self):
        d=self.valid_dxy(); d['ts']=NOW-61*60_000
        self.assertFalse(validate_dxy_context(d, NOW)[0])

    def test_news_clear_requires_full_coverage(self):
        ok, _, state=evaluate_news_context(self.valid_news(), 'EURUSD', NOW)
        self.assertTrue(ok); self.assertEqual(state['status'], 'clear')

    def test_news_stale_fails(self):
        n=self.valid_news(); n['checked_at']=NOW-6*60_000
        self.assertFalse(evaluate_news_context(n, 'EURUSD', NOW)[0])

    def test_news_window_too_short_fails(self):
        n=self.valid_news(); n['coverage_end_ms']=NOW+2*60*60_000
        self.assertFalse(evaluate_news_context(n, 'EURUSD', NOW)[0])

    def test_high_impact_pre_window_is_caution_not_block(self):
        n=self.valid_news(); n['events']=[{"currency":"USD", "impact":"high",
            "event_at_ms":NOW+20*60_000, "name":"NFP"}]
        ok, reason, state=evaluate_news_context(n, 'GBPUSD', NOW)
        self.assertTrue(ok); self.assertEqual(state['status'], 'caution')
        self.assertIn("قفل زمانی ندارد", reason)

    def test_high_impact_post_window_is_caution_not_block(self):
        n=self.valid_news(); n['events']=[{"currency":"EUR", "impact":"high",
            "event_at_ms":NOW-10*60_000, "name":"ECB"}]
        ok, reason, state=evaluate_news_context(n, 'EURUSD', NOW)
        self.assertTrue(ok); self.assertEqual(state['status'], 'caution')
        self.assertIn("قفل زمانی ندارد", reason)

    def test_old_high_impact_event_does_not_block(self):
        n=self.valid_news(); n['events']=[{"currency":"USD", "impact":"high",
            "event_at_ms":NOW-17*60_000, "name":"Old event"}]
        self.assertTrue(evaluate_news_context(n, 'EURUSD', NOW)[0])

    def test_irrelevant_currency_does_not_block_pair(self):
        n=self.valid_news(); n['events']=[{"currency":"JPY", "impact":"high",
            "event_at_ms":NOW+5*60_000, "name":"BOJ"}]
        self.assertTrue(evaluate_news_context(n, 'EURUSD', NOW)[0])

    def test_unknown_impact_fails_closed(self):
        n=self.valid_news(); n['events']=[{"currency":"USD", "impact":None,
            "event_at_ms":NOW+5*60_000, "name":"Unknown impact"}]
        self.assertFalse(evaluate_news_context(n, 'EURUSD', NOW)[0])

    def test_date_only_high_impact_today_is_caution_not_block(self):
        from datetime import datetime, timezone
        today=datetime.fromtimestamp(NOW/1000, tz=timezone.utc).date().isoformat()
        n=self.valid_news(); n['events']=[{"currency":"USD", "impact":"high",
            "event_at_ms":None, "all_day":True, "date_utc":today, "name":"All day release"}]
        ok, _reason, state = evaluate_news_context(n, 'EURUSD', NOW)
        self.assertTrue(ok)
        self.assertEqual(state["status"], "caution")

    def test_truncated_calendar_fails_closed(self):
        n=self.valid_news(); n['truncated']=True
        self.assertFalse(evaluate_news_context(n, 'EURUSD', NOW)[0])

if __name__ == '__main__':
    unittest.main()
