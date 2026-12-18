import unittest

from workspace_agent.tool_inventor import (
    evaluate_expression, invent_research_tools, validate_tool_spec,
)


class ToolInventorTests(unittest.TestCase):
    def test_invents_versioned_tools_without_approval_for_research(self):
        tools = invent_research_tools(family="SCALP", context_gaps=["DXY"], regime="TRANSITION")
        self.assertTrue(tools)
        self.assertTrue(all(validate_tool_spec(tool) for tool in tools))
        self.assertTrue(all(tool["approval_required_for_research"] is False for tool in tools))
        self.assertTrue(all(tool["live_activation_allowed"] is False for tool in tools))
        self.assertTrue(all(tool["lifecycle"] == "PROPOSED_NOT_TESTED" for tool in tools))

    def test_safe_expression_evaluation(self):
        expr = {"op": "divide", "left": {"feature": "momentum_5"}, "right": {"feature": "atr14"}}
        self.assertEqual(evaluate_expression(expr, {"momentum_5": 2, "atr14": 0.5}), 4.0)
        self.assertIsNone(evaluate_expression(expr, {"momentum_5": 2, "atr14": 0}))

    def test_rejects_unknown_feature_and_arbitrary_code(self):
        self.assertFalse(validate_tool_spec({
            "tool_id": "BAD", "lifecycle": "PROPOSED_NOT_TESTED",
            "expression": {"op": "exec", "value": "__import__('os')"},
        }))
        self.assertIsNone(evaluate_expression({"feature": "secret"}, {}))

    def test_family_filter_keeps_families_independent(self):
        scalp = invent_research_tools(family="SCALP")
        swing = invent_research_tools(family="SWING")
        self.assertNotEqual({x["tool_id"] for x in scalp}, {x["tool_id"] for x in swing})


if __name__ == "__main__":
    unittest.main()
