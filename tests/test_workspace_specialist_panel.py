import unittest
from workspace_agent.specialist_panel import run_specialist_panel, SPECIALISTS, FAMILY_NAMES


class SpecialistPanelTests(unittest.TestCase):
    def test_runs_six_parallel_specialist_reviews_and_four_family_synthesis(self):
        result = run_specialist_panel({"family_reports": {}})
        self.assertEqual(result["specialist_count"], 6)
        self.assertEqual(len(result["specialists"]), len(SPECIALISTS))
        self.assertEqual(set(result["family_synthesis"]), set(FAMILY_NAMES))
        self.assertEqual(result["execution_model"], "DETERMINISTIC_PARALLEL_SOFTWARE_SPECIALISTS")
        self.assertFalse(result["external_llm_agents_or_supercomputers_used"])
        self.assertFalse(result["live_strategy_change_allowed"])

    def test_missing_data_has_precedence_over_modeling(self):
        audit = {"family_reports": {
            "SCALP": {"signals_created": 0},
            "SWING": {"signals_created": 50, "resolved_proxy_count": 40, "ambiguous_count": 2},
            "MULTI_DAY": {"signals_created": 200, "resolved_proxy_count": 180, "cost_status": "MISSING"},
            "FUTURE_TURNING_POINT": {"signals_created": 200, "resolved_proxy_count": 180, "holdout_status": "NOT_REPORTED"},
        }}
        result = run_specialist_panel(audit)
        self.assertEqual(result["family_synthesis"]["SCALP"]["priority"], "DATA_AND_LABEL_REPAIR_FIRST")
        self.assertEqual(result["family_synthesis"]["SWING"]["priority"], "DATA_AND_LABEL_REPAIR_FIRST")
        self.assertEqual(result["family_synthesis"]["MULTI_DAY"]["priority"], "VALIDATION_AND_COSTS_BEFORE_METHOD_SELECTION")
        self.assertEqual(result["family_synthesis"]["FUTURE_TURNING_POINT"]["priority"], "VALIDATION_AND_COSTS_BEFORE_METHOD_SELECTION")

    def test_does_not_claim_holdout_or_live_strategy_access(self):
        result = run_specialist_panel({"family_reports": {}})
        self.assertFalse(result["holdout_accessed"])
        self.assertFalse(result["live_strategy_change_allowed"])
        for review in result["specialists"]:
            self.assertTrue(review["research_only"])


if __name__ == "__main__":
    unittest.main()
