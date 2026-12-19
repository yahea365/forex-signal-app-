import unittest
from workspace_agent.autonomous_evolution import build_autonomous_evolution_plan
from workspace_agent.research_director import FAMILIES


class AutonomousEvolutionTests(unittest.TestCase):
    def test_generates_one_independent_research_plan_per_family_without_approval(self):
        plan = build_autonomous_evolution_plan({"audit_day": "2026-12-18", "family_reports": {}})
        self.assertEqual(plan["generated_experiment_count"], 4)
        self.assertEqual([x["family"] for x in plan["generated_experiments"]], list(FAMILIES))
        self.assertTrue(plan["autonomous_research_generation_enabled"])
        self.assertFalse(plan["human_approval_required_for_research_generation"])
        self.assertFalse(plan["live_strategy_change_allowed"])
        self.assertFalse(plan["execution_enabled"])

    def test_no_data_triggers_coverage_repair_not_fake_performance(self):
        plan = build_autonomous_evolution_plan({"family_reports": {}})
        for row in plan["generated_experiments"]:
            self.assertEqual(row["daily_audit_weakness"], "NO_DAILY_SAMPLE")
            self.assertEqual(row["next_action"], "ACQUIRE_OR_VERIFY_FAMILY_OUTCOME_DATA")
            self.assertIsNone(row["sample_context"]["proxy_target_rate"])

    def test_low_sample_and_weak_family_get_different_actions(self):
        audit = {"family_reports": {
            "SCALP": {"signals_created": 8, "resolved_proxy_count": 4, "proxy_target_rate": 0.5},
            "SWING": {"signals_created": 30, "resolved_proxy_count": 25, "proxy_target_rate": 0.30},
            "MULTI_DAY": {"signals_created": 30, "resolved_proxy_count": 25, "proxy_target_rate": 0.55,
                          "ambiguous_count": 3},
            "FUTURE_TURNING_POINT": {"signals_created": 30, "resolved_proxy_count": 25, "proxy_target_rate": 0.55,
                                     "unverified_or_pending_count": 10},
        }}
        plan = build_autonomous_evolution_plan(audit)
        decisions = {x["family"]: x for x in plan["generated_experiments"]}
        self.assertEqual(decisions["SCALP"]["priority"], "SAMPLE_ADEQUACY")
        self.assertEqual(decisions["SWING"]["priority"], "FAILURE_MODE_RESEARCH")
        self.assertEqual(decisions["MULTI_DAY"]["priority"], "OUTCOME_LABEL_QUALITY")
        self.assertEqual(decisions["FUTURE_TURNING_POINT"]["priority"], "DATA_QUALITY")

    def test_shadow_selection_fails_closed_without_validated_candidates(self):
        plan = build_autonomous_evolution_plan({"family_reports": {}})
        selected = plan["shadow_method_selection"]["family_decisions"]
        self.assertTrue(all(selected[family]["state"] == "NO_VALIDATED_METHOD" for family in FAMILIES))
        self.assertTrue(all(selected[family]["live_change_allowed"] is False for family in FAMILIES))

    def test_generated_research_proposals_have_scientific_gates(self):
        plan = build_autonomous_evolution_plan({"family_reports": {}})
        for row in plan["generated_experiments"]:
            self.assertIn("untouched_holdout", row["required_gates"])
            self.assertIn("multiple_testing_correction", row["required_gates"])
            self.assertEqual(row["status"], "AUTO_GENERATED_RESEARCH_PROPOSAL_NOT_TESTED")


if __name__ == "__main__":
    unittest.main()
