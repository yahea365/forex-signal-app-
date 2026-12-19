import unittest

from workspace_agent.research_director import (
    FAMILIES,
    REQUIRED_GATES,
    PromotionPolicy,
    evaluate_candidate,
    generate_research_hypotheses,
    select_methods,
)


def valid_candidate(candidate_id="A", family="SCALP", session="LONDON", regime="TRENDING"):
    row = {
        "candidate_id": candidate_id,
        "family": family,
        "session": session,
        "regime": regime,
        "trade_count": 160,
        "net_expectancy": 0.8,
        "profit_factor": 1.25,
        "adjusted_p_value": 0.01,
        "fold_net_expectancies": [0.2, 0.5, 0.7],
        "cost_case_net_expectancies": [0.1, 0.3, 0.4],
        "fold_stability": 0.8,
        "calibration_score": 0.7,
    }
    row.update({gate: True for gate in REQUIRED_GATES})
    return row


class ResearchDirectorTests(unittest.TestCase):
    def test_candidate_passes_only_when_all_evidence_gates_pass(self):
        row = valid_candidate()
        self.assertTrue(evaluate_candidate(row)["eligible"])
        row["temporal_integrity_pass"] = False
        decision = evaluate_candidate(row)
        self.assertFalse(decision["eligible"])
        self.assertIn("GATE_NOT_PASSED:TEMPORAL_INTEGRITY_PASS", decision["reasons"])

    def test_negative_cost_case_blocks_candidate_even_if_other_metrics_are_good(self):
        row = valid_candidate()
        row["cost_case_net_expectancies"] = [0.2, -0.01]
        self.assertFalse(evaluate_candidate(row)["eligible"])

    def test_selection_is_independent_by_family_and_session(self):
        scalp = valid_candidate("SCALP_LDN")
        swing = valid_candidate("SWING_LDN", "SWING")
        asia = valid_candidate("SCALP_ASIA", session="ASIA")
        result = select_methods([scalp, swing, asia], session="LONDON", regime="TRENDING")
        self.assertEqual(result["family_decisions"]["SCALP"]["selected_candidate_id"], "SCALP_LDN")
        self.assertEqual(result["family_decisions"]["SWING"]["selected_candidate_id"], "SWING_LDN")
        self.assertEqual(result["family_decisions"]["MULTI_DAY"]["state"], "NO_VALIDATED_METHOD")
        self.assertTrue(result["family_decisions"]["SCALP"]["automatic_shadow_selection"])
        self.assertFalse(result["family_decisions"]["SCALP"]["human_approval_required"])
        self.assertFalse(result["family_decisions"]["SCALP"]["live_change_allowed"])

    def test_failed_candidate_never_becomes_selected(self):
        row = valid_candidate()
        row["out_of_sample_pass"] = False
        result = select_methods([row], session="LONDON", regime="TRENDING")
        self.assertEqual(result["family_decisions"]["SCALP"]["state"], "NO_VALIDATED_METHOD")

    def test_insufficient_sample_is_fail_closed(self):
        row = valid_candidate()
        row["trade_count"] = 99
        self.assertFalse(evaluate_candidate(row, PromotionPolicy(min_trades=100))["eligible"])

    def test_hypotheses_are_questions_not_claimed_methods(self):
        items = generate_research_hypotheses({
            "family": "SCALP", "session": "LONDON", "regime": "TRANSITION",
            "feed_gaps": ["DXY"], "frequency_shortfall": True,
            "repeated_failures": True,
        })
        self.assertEqual(len(items), 3)
        self.assertTrue(all(x["status"] == "PROPOSED_NOT_TESTED" for x in items))
        self.assertTrue(all("required_work" in x for x in items))


if __name__ == "__main__":
    unittest.main()
