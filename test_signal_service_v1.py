import unittest
from unittest.mock import patch
from signal_service_v1 import analyze_one, scan

NOW = 2_000_000_000_000

def base_snapshot():
    return {
        "quotes": {s: {"bid": 1.1, "ask": 1.10005, "ts": NOW-1000, "source": "TEST_FEED"}
                   for s in ("EURUSD", "GBPUSD")},
        "dxy": {"trend": "NEUTRAL", "value": 104.2, "timeframe": "H1",
                "method": "EMA20/EMA50 on closed H1 bars", "ts": NOW-30_000, "source": "TEST_DXY"},
        "news": {"status": "clear", "checked_at": NOW-10_000, "source": "TEST_CALENDAR",
                 "coverage_complete": True, "truncated": False,
                 "coverage_start_ms": NOW-20*60_000, "coverage_end_ms": NOW+8*60*60_000,
                 "events": []},
        "bars": {s: {} for s in ("EURUSD", "GBPUSD")},
    }

class SignalServiceTests(unittest.TestCase):
    def test_missing_quote_waits(self):
        p=base_snapshot(); p["quotes"].pop("EURUSD")
        self.assertEqual(analyze_one("EURUSD", "SCALP", p, NOW)["status"], "WAIT")

    def test_stale_dxy_waits(self):
        p=base_snapshot(); p["dxy"]["ts"] = NOW-2*60*60_000
        self.assertIn("DXY", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_missing_dxy_source_waits(self):
        p=base_snapshot(); p["dxy"].pop("source")
        self.assertIn("منبع", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_dxy_requires_numeric_level_and_method(self):
        p=base_snapshot(); p["dxy"].pop("value")
        self.assertIn("سطح عددی", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_stale_news_check_waits(self):
        p=base_snapshot(); p["news"]["checked_at"] = NOW-10*60_000
        self.assertIn("تقویم", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_unknown_news_waits(self):
        p=base_snapshot(); p["news"]["status"] = "unknown"
        self.assertIn("تأییدشده", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_incomplete_calendar_waits(self):
        p=base_snapshot(); p["news"]["coverage_complete"] = False
        self.assertIn("کامل نیست", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_high_impact_usd_event_blocks_eurusd(self):
        p=base_snapshot(); p["news"]["events"] = [{"currency":"USD", "impact":"high",
            "event_at_ms": NOW+10*60_000, "name":"US CPI"}]
        self.assertIn("محدوده ممنوعیت", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_high_impact_gbp_event_does_not_block_eurusd(self):
        p=base_snapshot(); p["news"]["events"] = [{"currency":"GBP", "impact":"high",
            "event_at_ms": NOW+10*60_000, "name":"UK CPI"}]
        self.assertEqual(analyze_one("EURUSD", "SCALP", p, NOW)["status"], "WAIT")
        self.assertNotIn("محدوده ممنوعیت", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_unknown_impact_relevant_event_fails_closed(self):
        p=base_snapshot(); p["news"]["events"] = [{"currency":"USD", "impact":None,
            "event_at_ms": NOW+10*60_000, "name":"Unrated USD event"}]
        self.assertIn("اهمیت", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_truncated_calendar_fails_closed(self):
        p=base_snapshot(); p["news"]["truncated"] = True
        self.assertIn("ناقص", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])


    def test_invalid_bid_ask_waits(self):
        p=base_snapshot(); p["quotes"]["EURUSD"]["ask"] = float("nan")
        self.assertIn("Bid/Ask", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_excessive_spread_waits_at_gateway(self):
        p=base_snapshot(); p["quotes"]["EURUSD"]["ask"] = 1.10020
        self.assertIn("اسپرد", analyze_one("EURUSD", "SCALP", p, NOW)["reason"])

    def test_news_research_overlay_is_attached_but_explicitly_non_decisional(self):
        p = base_snapshot()
        p["news"]["events"] = [{"currency":"USD", "impact":"high",
            "event_at_ms":NOW-10*60_000, "name":"US CPI"}]
        with patch("signal_service_v1.signal_engine_v2.analyze",
                   return_value={"status":"SIGNAL", "score":71}) as engine:
            result = analyze_one("EURUSD", "SCALP", p, NOW)
        self.assertEqual(result["status"], "SIGNAL")
        self.assertEqual(result["score"], 71)
        engine_payload = engine.call_args.args[0]
        self.assertNotIn("news_research_context", engine_payload)
        overlay = result["news_research_context"]
        self.assertEqual(overlay["state"], "AVAILABLE")
        self.assertFalse(overlay["affects_signal_score"])
        self.assertFalse(overlay["creates_trade_direction"])
        self.assertEqual(overlay["events"][0]["currency"], "USD")

    def test_scan_always_returns_four_independent_results_and_no_execution(self):
        r=scan(base_snapshot(), NOW)
        self.assertFalse(r["execution_enabled"])
        self.assertEqual(r["summary"]["waiting"], 4)
        self.assertEqual(set(r["symbols"]), {"EURUSD", "GBPUSD"})
        self.assertEqual(set(r["symbols"]["EURUSD"]), {"SCALP", "SWING"})

if __name__ == "__main__":
    unittest.main(verbosity=2)
