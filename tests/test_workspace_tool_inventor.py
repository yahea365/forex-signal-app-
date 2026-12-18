import unittest

from workspace_agent.tool_inventor import (
    evaluate_expression, evaluate_invented_tools, invent_research_tools, validate_tool_spec,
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

    def test_invented_tools_evaluate_only_from_available_market_features(self):
        specs = invent_research_tools(family="SCALP")
        intelligence = [{
            "engine_id": "MARKET_INTELLIGENCE_PRICE_ACTION",
            "symbol": "EURUSD",
            "facts": {"timeframes": {
                "M15": {"status": "AVAILABLE", "momentum_5": 0.001, "atr14": 0.002,
                        "return_volatility_20": 0.0005, "efficiency_ratio_20": 0.6,
                        "adx14": 30, "range_position_20": 0.8, "trend_structure": "UP"},
                "H4": {"status": "AVAILABLE", "trend_structure": "UP"},
            }},
        }]
        values = evaluate_invented_tools(specs, intelligence)
        self.assertTrue(values)
        self.assertTrue(all(x["status"] == "VALUE_AVAILABLE" for x in values))
        self.assertTrue(all(x["predictive_validity_established"] is False for x in values))


if __name__ == "__main__":
    unittest.main()
