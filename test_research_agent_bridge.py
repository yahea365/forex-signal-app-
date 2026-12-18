import unittest
from types import SimpleNamespace
from unittest import mock

from app import api_server


class ResearchAgentBridgeTests(unittest.TestCase):
    def test_scan_token_is_limited_to_exact_post_route(self):
        env = {"ELIA_RESEARCH_AGENT_TOKEN": "scan-secret"}
        self.assertTrue(api_server._research_agent_token_valid(
            "/api/research-agent/scan", "POST", "scan-secret", env))
        self.assertFalse(api_server._research_agent_token_valid(
            "/api/research-agent/scan", "GET", "scan-secret", env))
        self.assertFalse(api_server._research_agent_token_valid(
            "/api/history", "POST", "scan-secret", env))
        self.assertFalse(api_server._research_agent_token_valid(
            "/api/scan/now", "POST", "scan-secret", env))
        self.assertFalse(api_server._research_agent_token_valid(
            "/api/research-agent/scan", "POST", "wrong", env))

    def test_readonly_token_is_limited_to_two_get_routes(self):
        env = {"ELIA_QUANT_READONLY_TOKEN": "read-secret"}
        for path in ("/api/market-candles", "/api/market-context"):
            self.assertTrue(api_server._research_agent_readonly_token_valid(
                path, "GET", "read-secret", env))
        self.assertFalse(api_server._research_agent_readonly_token_valid(
            "/api/history", "GET", "read-secret", env))
        self.assertFalse(api_server._research_agent_readonly_token_valid(
            "/api/market-candles", "POST", "read-secret", env))
        self.assertFalse(api_server._research_agent_readonly_token_valid(
            "/api/market-context", "GET", "wrong", env))

    def test_v3_views_only_promote_meta_active_candidates(self):
        result = {
            "generated_at_ms": 123,
            "symbols": {
                "USDJPY": {"signals": [
                    {"engine": "SCALP", "direction": "BUY", "entry": 150.12349,
                     "stop_loss": 150.01249, "take_profits": [150.23449, 150.34549],
                     "score": 4.2, "governance": {"warnings": []}, "meta_decision": {"state": "ACTIVE", "reason_codes": []}},
                    {"engine": "SWING", "direction": "SELL", "entry": 151.1234,
                     "stop_loss": 151.2345, "take_profits": [151.012, 150.901, 150.8],
                     "score": 3.8, "governance": {"warnings": []}, "meta_decision": {"state": "WATCHLIST", "reason_codes": ["LOW_LIQUIDITY_SESSION"]}},
                ]}
            },
            "meta_governance": {"decisions": [
                {"symbol": "USDJPY", "candidate_index": 0, "decision": "REVIEW"},
                {"symbol": "USDJPY", "candidate_index": 1, "decision": "ACTIVE",
                 "reason_codes": ["LOW_LIQUIDITY_SESSION"]},
            ]},
        }
        display, cards, audit = api_server._build_v3_signal_views(result)
        self.assertEqual(display["summary"]["signals"], 1)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["symbol"], "USDJPY")
        self.assertEqual(cards[0]["entry"], 150.123)
        self.assertEqual(display["symbols"]["USDJPY"]["SCALP"]["status"], "SIGNAL")
        self.assertEqual(display["symbols"]["USDJPY"]["SWING"]["status"], "WAIT")
        self.assertEqual(audit["USDJPY"]["SWING"]["status"], "WAIT")
        self.assertFalse(display["execution_enabled"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
