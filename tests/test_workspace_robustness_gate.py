import unittest
from scripts.workspace_robustness_gate import evaluate, EXPECTED_COSTS

class RobustnessGateTests(unittest.TestCase):
    def row(self, cost, vals, trades_each=40, nested=True):
        label = {"name": cost} if nested else cost
        return {"symbol":"EURUSD","family":"SCALP","strategy":"TEST","param_id":"P1",
                "timeframe":"H4","cost":label,"trades":trades_each*3,
                "folds":[{"expectancy_pips":v,"trades":trades_each} for v in vals]}

    def report(self, vals_by_cost, trades_each=40, nested=True):
        return {"strategies":[self.row(c, vals, trades_each, nested) for c, vals in vals_by_cost.items()]}

    def test_passes_actual_sweep_string_cost_schema(self):
        r=evaluate(self.report({c:[1.0,2.0,.5] for c in EXPECTED_COSTS},nested=False))
        self.assertEqual(r["robust_candidates"],1)
        self.assertTrue(r["results"][0]["robustness_gate_pass"])

    def test_passes_complete_positive_nested_cost_fold_matrix(self):
        r=evaluate(self.report({c:[1.0,2.0,.5] for c in EXPECTED_COSTS}))
        self.assertEqual(r["robust_candidates"],1)
        self.assertTrue(r["results"][0]["robustness_gate_pass"])

    def test_rejects_one_negative_fold_even_if_other_costs_win(self):
        vals={c:[1,2,3] for c in EXPECTED_COSTS}
        vals["stress_sensitivity"]=[1,-.01,3]
        r=evaluate(self.report(vals))
        self.assertEqual(r["robust_candidates"],0)

    def test_rejects_sample_count_pooled_across_cost_runs(self):
        r=evaluate(self.report({c:[1,2,3] for c in EXPECTED_COSTS},trades_each=10))
        self.assertEqual(r["robust_candidates"],0)
        self.assertFalse(r["results"][0]["each_cost_run_sample_gate_pass"])

    def test_rejects_missing_cost_scenario(self):
        vals={c:[1,2,3] for c in EXPECTED_COSTS}
        vals.pop("stress_sensitivity")
        r=evaluate(self.report(vals))
        self.assertEqual(r["robust_candidates"],0)
        self.assertEqual(r["results"][0]["missing_cost_scenarios"],["stress_sensitivity"])

    def test_rejects_duplicate_cost_scenario(self):
        rows=[self.row(c,[1,2,3]) for c in EXPECTED_COSTS]
        rows.append(self.row("optimistic_sensitivity",[1,2,3]))
        r=evaluate({"strategies":rows})
        self.assertEqual(r["robust_candidates"],0)
        self.assertTrue(r["results"][0]["duplicate_cost_scenarios"])

    def test_rejects_null_metrics_and_bad_fold_count(self):
        rows=[self.row(c,[1,None,3]) for c in EXPECTED_COSTS]
        rows[0]["folds"]=rows[0]["folds"][:2]
        r=evaluate({"strategies":rows})
        self.assertEqual(r["robust_candidates"],0)

    def test_timeframes_are_screened_as_separate_groups(self):
        rows=[self.row(c,[1,2,3]) for c in EXPECTED_COSTS]
        d1=[dict(row,timeframe="D1") for row in rows]
        r=evaluate({"strategies":rows+d1})
        self.assertEqual(r["robust_candidates"],2)
        self.assertEqual({x["timeframe"] for x in r["results"]},{"H4","D1"})

    def test_never_enables_execution(self):
        r=evaluate(self.report({c:[1,2,3] for c in EXPECTED_COSTS}))
        self.assertFalse(r["execution_enabled"])
        self.assertTrue(r["research_only"])

if __name__ == "__main__":
    unittest.main()
