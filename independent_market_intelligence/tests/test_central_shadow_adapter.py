import unittest
from app.research.central_shadow_adapter import normalize_central_result


class CentralShadowAdapterTests(unittest.TestCase):
    def test_extracts_all_four_families_and_keeps_context(self):
        families = ["SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT"]
        result = {"final_decision_engine": {"decisions": [
            {"candidate_id": f"c{i}", "family": family, "symbol": "EURUSD",
             "side": "BUY", "status": "ACCEPTED", "session": "EUROPE",
             "regime": "TREND", "timestamp": "2026-12-19T10:00:00+01:00",
             "snapshot_id": "snap-1"}
            for i, family in enumerate(families)
        ]}}
        events = normalize_central_result(result)
        self.assertEqual([e["family"] for e in events], families)
        self.assertTrue(all(e["metadata_complete"] for e in events))
        self.assertTrue(all(e["shadow_only"] and not e["execution_enabled"] for e in events))
        self.assertEqual(events[0]["snapshot_timestamp"], "2026-12-19T09:00:00+00:00")

    def test_rejection_reason_is_preserved_and_missing_context_is_not_guessed(self):
        result = {"candidates": [{"id": "x", "family": "SWING",
                                 "status": "REJECTED", "reason": "LOW_LIQUIDITY"}]}
        event = normalize_central_result(result)[0]
        self.assertEqual(event["reason"], "LOW_LIQUIDITY")
        self.assertFalse(event["metadata_complete"])
        self.assertIsNone(event["symbol"])
        self.assertIsNone(event["session"])

    def test_bad_timezone_and_unknown_family_are_not_promoted(self):
        result = {"decisions": [
            {"id": "x", "family": "SCALP", "timestamp": "2026-12-19T10:00:00"},
            {"id": "y", "family": "UNLISTED"},
        ]}
        events = normalize_central_result(result)
        self.assertEqual(len(events), 1)
        self.assertIsNone(events[0]["snapshot_timestamp"])
        self.assertFalse(events[0]["metadata_complete"])

    def test_source_observations_are_preserved_without_timestamp_inference(self):
        observations = [{
            "evidence_id": "bars-1", "source_id": "vendor-bars-v1",
            "observed_at": "2026-12-19T09:59:00Z",
        }]
        event = normalize_central_result({"candidates": [{
            "id": "with-source-time", "family": "SCALP",
            "timestamp": "2026-12-19T10:00:00Z",
            "source_observations": observations,
        }]})[0]
        self.assertEqual(list(event["source_observations"]), observations)
        self.assertNotEqual(event["event_time"], observations[0]["observed_at"])

    def test_duplicate_candidate_is_deduplicated(self):
        candidate = {"id": "same", "family": "SCALP", "status": "WATCHLIST"}
        result = {"decisions": [candidate, candidate]}
        self.assertEqual(len(normalize_central_result(result)), 1)


if __name__ == "__main__":
    unittest.main()
