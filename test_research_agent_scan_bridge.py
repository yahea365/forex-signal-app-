import unittest
from types import SimpleNamespace
from unittest import mock

from fastapi import HTTPException
from app import api_server


class ResearchAgentScanBridgeTests(unittest.TestCase):
    def test_service_token_is_limited_to_exact_post_route(self):
        env = {"ELIA_RESEARCH_AGENT_TOKEN": "unit-test-secret"}
        self.assertTrue(api_server._research_agent_scan_token_valid(
            "/api/research-agent/scan", "POST", "unit-test-secret", env))
        self.assertFalse(api_server._research_agent_scan_token_valid(
            "/api/research-agent/scan", "GET", "unit-test-secret", env))
        self.assertFalse(api_server._research_agent_scan_token_valid(
            "/api/history", "POST", "unit-test-secret", env))
        self.assertFalse(api_server._research_agent_scan_token_valid(
            "/api/scan/now", "POST", "unit-test-secret", env))
        self.assertFalse(api_server._research_agent_scan_token_valid(
            "/api/research-agent/scan", "POST", "wrong", env))
        self.assertFalse(api_server._research_agent_scan_token_valid(
            "/api/research-agent/scan", "POST", "unit-test-secret", {}))

    def test_service_route_calls_existing_core_and_returns_non_execution_result(self):
        request = SimpleNamespace(state=SimpleNamespace(auth_role="service"))
        result = {"status": "WAIT", "summary": {"signals": 0}, "execution_enabled": False}
        with mock.patch.object(api_server, "scan_v3_now", return_value=result) as scan:
            response = api_server.research_agent_scan(request)
        scan.assert_called_once_with()
        self.assertTrue(response["research_agent"]["triggered"])
        self.assertFalse(response["research_agent"]["execution_enabled"])

    def test_user_role_cannot_use_service_route_without_normal_auth_path(self):
        request = SimpleNamespace(state=SimpleNamespace(auth_role="user"))
        with self.assertRaises(HTTPException) as raised:
            api_server.research_agent_scan(request)
        self.assertEqual(raised.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
