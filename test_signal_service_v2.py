import unittest
from unittest.mock import patch

import signal_service_v2 as service

class SignalServiceV2Tests(unittest.TestCase):
    def test_scan_v3_returns_all_four_independent_slots(self):
        payload = {"symbol": "EURUSD", "mode": "SCALP", "now_ms": 1700000000000}
        fake = {
            "status": "WAIT", "message": "فعلاً وارد معامله نشو",
            "strategy_version": "signal-engine-v3.0-experimental",
            "comparison_status": "V3_WAIT",
        }
        with patch.object(service, "_prepare_payload", return_value=(payload, None)), \
             patch.object(service, "analyze", return_value=dict(fake)):
            result = service.scan_v3({}, now_ms=1700000000000)
        self.assertEqual(set(result["symbols"]), {"EURUSD", "GBPUSD"})
        self.assertEqual(set(result["symbols"]["EURUSD"]), {"SCALP", "SWING"})
        self.assertEqual(result["summary"], {"signals": 0, "waiting": 4})
        self.assertFalse(result["execution_enabled"])

    def test_rejected_market_context_is_not_passed_to_engine(self):
        rejected = {"status": "WAIT", "reason": "missing external context"}
        with patch.object(service, "_prepare_payload", return_value=(None, rejected)), \
             patch.object(service, "analyze") as analyze:
            result = service.analyze_one_v3("EURUSD", "SCALP", {}, 1700000000000)
        analyze.assert_not_called()
        self.assertEqual(result["status"], "WAIT")
        self.assertEqual(result["comparison_status"], "V3_WAIT")

if __name__ == "__main__":
    unittest.main()
