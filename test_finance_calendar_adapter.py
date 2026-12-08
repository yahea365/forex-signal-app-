import unittest
from datetime import datetime, timezone
from finance_calendar_adapter import normalize_finance_calendar
from market_context_gate_v1 import evaluate_news_context

NOW = int(datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)


def payload(events=None, **overrides):
    data = {
        "from": "2026-12-05", "to": "2026-12-12", "count": len(events or []),
        "total": len(events or []), "truncated": False, "more_on_paid_plans": 0,
        "generated_at": "2026-12-05T11:55:00Z", "events": events or [],
        "attribution": {"source": "Finance Calendar", "url": "https://www.financecalendar.com", "terms": "terms"},
    }
    data.update(overrides)
    return data


class FinanceCalendarAdapterTests(unittest.TestCase):
    def adapt(self, data, pair="EURUSD"):
        return normalize_finance_calendar(data, pair=pair, fetched_at_ms=NOW, now_ms=NOW)

    def test_empty_complete_calendar_normalizes(self):
        result = self.adapt(payload())
        self.assertEqual(result["status"], "clear")
        self.assertTrue(result["coverage_complete"])
        self.assertTrue(evaluate_news_context(result, "EURUSD", NOW)[0])

    def test_us_event_maps_to_usd_for_both_pairs(self):
        row = {"id":"nfp", "series_code":"us-nfp", "name":"NFP", "country":"US",
               "category":"economic-indicators", "impact":"high", "date":"2026-12-05",
               "release_at_utc":"2026-12-05T12:10:00Z", "time_precision":"exact",
               "all_day":False, "status":"confirmed", "source_url":None, "source_name":"BLS", "url":None}
        for pair in ("EURUSD", "GBPUSD"):
            result = self.adapt(payload([row]), pair)
            self.assertEqual(result["events"][0]["currency"], "USD")
            self.assertFalse(evaluate_news_context(result, pair, NOW)[0])

    def test_eurozone_event_maps_to_eur_only(self):
        row = {"id":"ecb", "series_code":"ecb-rate", "name":"ECB", "country":"EU",
               "category":"central-banks-monetary-policy", "impact":"high", "date":"2026-12-05",
               "release_at_utc":"2026-12-05T12:10:00Z", "time_precision":"exact",
               "all_day":False, "status":"confirmed", "source_url":None, "source_name":"ECB", "url":None}
        self.assertEqual(self.adapt(payload([row]), "EURUSD")["events"][0]["currency"], "EUR")
        self.assertEqual(self.adapt(payload([row]), "GBPUSD")["events"], [])

    def test_unknown_country_fails_closed(self):
        row = {"id":"x", "name":"Unknown", "country":None, "impact":"high", "date":"2026-12-05",
               "release_at_utc":"2026-12-05T12:10:00Z", "all_day":False}
        result = self.adapt(payload([row]))
        self.assertFalse(result["coverage_complete"])
        self.assertFalse(evaluate_news_context(result, "EURUSD", NOW)[0])

    def test_more_paid_records_fails_closed(self):
        result = self.adapt(payload(more_on_paid_plans=2))
        self.assertFalse(result["coverage_complete"])
        self.assertFalse(evaluate_news_context(result, "EURUSD", NOW)[0])

    def test_truncated_fails_closed(self):
        result = self.adapt(payload(truncated=True))
        self.assertFalse(result["coverage_complete"])

    def test_count_mismatch_fails_closed(self):
        result = self.adapt(payload(total=4))
        self.assertFalse(result["coverage_complete"])

    def test_old_snapshot_fails_closed(self):
        result = self.adapt(payload(generated_at="2026-12-05T08:00:00Z"))
        self.assertEqual(result["status"], "unknown")

    def test_timezone_naive_generated_at_fails_closed(self):
        result = self.adapt(payload(generated_at="2026-12-05T11:55:00"))
        self.assertEqual(result["status"], "unknown")

    def test_bad_attribution_fails_closed(self):
        result = self.adapt(payload(attribution={"url":"https://example.com"}))
        self.assertEqual(result["status"], "unknown")

    def test_cancelled_event_ignored(self):
        row = {"id":"c", "name":"Cancelled", "country":"US", "impact":"high", "date":"2026-12-05",
               "release_at_utc":"2026-12-05T12:10:00Z", "all_day":False, "status":"cancelled"}
        result = self.adapt(payload([row]))
        self.assertEqual(result["events"], [])

    def test_all_day_high_impact_preserves_date_only(self):
        row = {"id":"holiday", "name":"US release", "country":"US", "impact":"high", "date":"2026-12-05",
               "release_at_utc":None, "all_day":True, "status":"confirmed"}
        result = self.adapt(payload([row]))
        self.assertIsNone(result["events"][0]["event_at_ms"])
        self.assertFalse(evaluate_news_context(result, "EURUSD", NOW)[0])

    def test_optional_actual_forecast_fields_are_preserved_with_publication_time(self):
        row = {"id":"cpi", "name":"CPI", "country":"US", "impact":"high",
               "date":"2026-12-05", "release_at_utc":"2026-12-05T12:10:00Z",
               "actual":3.4, "forecast":3.1, "previous":3.0,
               "actual_published_at_utc":"2026-12-05T12:10:03Z",
               "currency_bias":"positive"}
        event = self.adapt(payload([row]))["events"][0]
        self.assertEqual(event["actual"], 3.4)
        self.assertEqual(event["forecast"], 3.1)
        self.assertEqual(event["previous"], 3.0)
        self.assertEqual(event["actual_published_at_ms"],
                         int(datetime(2026, 12, 5, 12, 10, 3, tzinfo=timezone.utc).timestamp()*1000))
        self.assertEqual(event["currency_bias"], "positive")

    def test_unsupported_pair_fails_closed(self):
        result = self.adapt(payload(), "USDJPY")
        self.assertEqual(result["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
