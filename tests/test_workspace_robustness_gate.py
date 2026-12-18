import unittest
from scripts.workspace_robustness_gate import evaluate

class RobustnessGateTests(unittest.TestCase):
    def row(self, cost, vals, trades=10):
        return {"symbol":"EURUSD","family":"SCALP","strategy":"TEST","param_id":"P1","cost":{"name":cost},
                "trades":trades,"folds":[{"expectancy_pips":v,"trades":t} for v,t in zip(vals,[6,6,6])]}

    def test_rejects_one_negative_cost_fold(self):
        r=evaluate({"strategies":[self.row("low",[1,2,3]),self.row("high",[1,-.1,2])]})
        self.assertEqual(r["robust_candidates"],0)
        self.assertFalse(r["results"][0]["robustness_gate_pass"])

    def test_accepts_positive_costs_with_sample_floor(self):
        r=evaluate({"strategies":[self.row("low",[1,2,3],50),self.row("mid",[.5,1,2],50),self.row("high",[.2,.3,1],50)]})
        self.assertEqual(r["robust_candidates"],1)
        self.assertTrue(r["results"][0]["robustness_gate_pass"])

    def test_rejects_null_metrics(self):
        r=evaluate({"strategies":[self.row("low",[1,None,3],50)]})
        self.assertEqual(r["robust_candidates"],0)

if __name__ == "__main__":
    unittest.main()
