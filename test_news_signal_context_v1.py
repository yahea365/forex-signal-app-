import unittest

from news_signal_context_v1 import build_news_signal_context

NOW = 2_000_000_000_000
M5 = 5 * 60_000


def event(**extra):
    row = {"currency": "USD", "impact": "high", "event_at_ms": NOW - 2*M5,
           "name": "US CPI"}
    row.update(extra)
    return row


class NewsSignalContextTests(unittest.TestCase):
    def test_verified_news_context_can_weight_but_never_create_a_trade(self):
        result = build_news_signal_context({"events": [event()]}, "EURUSD", {}, NOW)
        self.assertEqual(result["state"], "AVAILABLE")
        self.assertTrue(result["affects_signal_score"])
        self.assertFalse(result["creates_trade_direction"])

    def test_raw_surprise_requires_published_timestamp(self):
        result = build_news_signal_context(
            {"events": [event(actual=3.4, forecast=3.1)]}, "EURUSD", {}, NOW)
        self.assertIsNone(result["events"][0]["raw_surprise"])
        self.assertFalse(result["events"][0]["actual_forecast_available"])

    def test_known_cpi_surprise_uses_explicit_event_semantics(self):
        result = build_news_signal_context(
            {"events": [event(actual=3.4, forecast=3.1,
                              actual_published_at_ms=NOW-2*M5+1000)]},
            "EURUSD", {}, NOW)
        row = result["events"][0]
        self.assertAlmostEqual(row["raw_surprise"], 0.3)
        self.assertEqual(row["currency_bias"], "positive")
        self.assertEqual(row["currency_bias_source"], "event_semantics")
        self.assertEqual(row["pair_bias"], "negative")

    def test_known_cpi_surprise_is_classified_but_requires_actual_publication(self):
        result = build_news_signal_context(
            {"events": [event(name="US CPI YoY", actual=3.4, forecast=3.1,
                              actual_published_at_ms=NOW-2*M5+1000)]},
            "EURUSD", {}, NOW)
        row = result["events"][0]
        self.assertEqual(row["currency_bias"], "positive")
        self.assertEqual(row["currency_bias_source"], "event_semantics")
        self.assertEqual(row["pair_bias"], "negative")

    def test_higher_unemployment_claims_are_negative_for_currency(self):
        result = build_news_signal_context(
            {"events": [event(name="US Initial Jobless Claims", actual=230,
                              forecast=210, actual_published_at_ms=NOW-2*M5+1000)]},
            "EURUSD", {}, NOW)
        self.assertEqual(result["events"][0]["currency_bias"], "negative")

    def test_unmapped_indicator_is_never_guessed(self):
        result = build_news_signal_context(
            {"events": [event(name="Consumer Confidence Index", actual=102,
                              forecast=99, actual_published_at_ms=NOW-2*M5+1000)]},
            "EURUSD", {}, NOW)
        self.assertEqual(result["events"][0]["currency_bias"], "unavailable")

    def test_explicit_currency_bias_is_inverted_for_quote_currency(self):
        result = build_news_signal_context(
            {"events": [event(currency_bias="positive")]}, "EURUSD", {}, NOW)
        self.assertEqual(result["events"][0]["pair_bias"], "negative")

    def test_base_currency_bias_is_preserved(self):
        result = build_news_signal_context(
            {"events": [event(currency="GBP", currency_bias="positive")]},
            "GBPUSD", {}, NOW)
        self.assertEqual(result["events"][0]["pair_bias"], "positive")

    def test_only_fully_closed_m5_bars_are_used(self):
        bars = [
            {"ts": NOW-4*M5, "close": 1.1000, "complete": True},
            {"ts": NOW-2*M5, "close": 1.1010, "complete": True},
            {"ts": NOW-M5, "close": 1.1050, "complete": False},
        ]
        result = build_news_signal_context({"events": [event()]}, "EURUSD",
                                           {"M5": bars}, NOW)
        reaction = result["events"][0]["reaction"]
        self.assertEqual(reaction["status"], "measured")
        self.assertEqual(reaction["direction"], "UP")
        self.assertAlmostEqual(reaction["change_pips"], 10.0)

    def test_first_complete_m5_candle_containing_release_is_measured(self):
        event_at = NOW - 8*60_000
        bars = [
            {"ts": NOW-3*M5, "close": 1.1000, "complete": True},
            {"ts": NOW-2*M5, "close": 1.1010, "complete": True},
            {"ts": NOW-M5, "close": 1.1020, "complete": True},
        ]
        result = build_news_signal_context(
            {"events": [event(event_at_ms=event_at)]}, "EURUSD",
            {"M5": bars}, NOW)
        reaction = result["events"][0]["reaction"]
        self.assertEqual(reaction["status"], "measured")
        self.assertEqual(reaction["observed_candle_open_ms"], NOW-2*M5)
        self.assertAlmostEqual(reaction["change_pips"], 10.0)

    def test_reaction_uses_actual_publication_time_not_scheduled_time(self):
        scheduled = NOW - 15*M5
        published = NOW - 2*M5 + 1000
        bars = [
            {"ts": NOW-4*M5, "close": 1.1000, "complete": True},
            {"ts": NOW-3*M5, "close": 1.1010, "complete": True},
            {"ts": NOW-2*M5, "close": 1.1020, "complete": True},
            {"ts": NOW-M5, "close": 1.1030, "complete": True},
        ]
        result = build_news_signal_context(
            {"events": [event(event_at_ms=scheduled, actual=3.4, forecast=3.1,
                              actual_published_at_ms=published)]},
            "EURUSD", {"M5": bars}, NOW)
        reaction = result["events"][0]["reaction"]
        self.assertEqual(reaction["observed_candle_open_ms"], NOW-2*M5)
        self.assertEqual(result["events"][0]["actual_published_at_ms"], published)

    def test_future_event_is_not_used(self):
        result = build_news_signal_context(
            {"events": [event(event_at_ms=NOW+M5)]}, "EURUSD", {}, NOW)
        self.assertEqual(result["events"], [])
        self.assertEqual(result["state"], "NO_RELEASED_EVENTS")

    def test_irrelevant_currency_is_excluded(self):
        result = build_news_signal_context(
            {"events": [event(currency="GBP")]}, "EURUSD", {}, NOW)
        self.assertEqual(result["events"], [])

    def test_non_finite_surprise_is_rejected(self):
        result = build_news_signal_context(
            {"events": [event(actual=float("nan"), forecast=1.0,
                              actual_published_at_ms=NOW-1)]},
            "EURUSD", {}, NOW)
        self.assertIsNone(result["events"][0]["raw_surprise"])

    def test_invalid_pair_fails_closed(self):
        result = build_news_signal_context({"events": []}, "USDJPY", {}, NOW)
        self.assertEqual(result["state"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
