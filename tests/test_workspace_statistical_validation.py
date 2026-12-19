import importlib.util
import unittest
from pathlib import Path
SCRIPT=Path(__file__).resolve().parents[1]/"scripts"/"workspace_statistical_validation.py"
SPEC=importlib.util.spec_from_file_location("stat_validation",SCRIPT)
MODULE=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class StatisticalValidationTests(unittest.TestCase):
    def test_small_samples_fail_closed(self):
        p,mean,se=MODULE.hac_one_sided_p([1.0]*10)
        self.assertEqual(p,1.0)
        self.assertIsNone(mean)
        self.assertIsNone(se)
        self.assertIsNone(MODULE.block_bootstrap_ci([1.0]*10,1))

    def test_degenerate_positive_hac_variance_fails_closed(self):
        p,mean,se=MODULE.hac_one_sided_p([1.0]*30)
        self.assertEqual(p,1.0)
        self.assertEqual(mean,1.0)
        self.assertIsNone(se)

    def test_hac_detects_direction_not_just_win_rate(self):
        positive=[1.0,1.2,.8,1.1,.9]*10
        negative=[-1.0,-1.2,-.8,-1.1,-.9]*10
        p_pos,mean_pos,se_pos=MODULE.hac_one_sided_p(positive)
        p_neg,mean_neg,se_neg=MODULE.hac_one_sided_p(negative)
        self.assertGreater(mean_pos,0)
        self.assertLess(p_pos,.05)
        self.assertLess(mean_neg,0)
        self.assertGreater(p_neg,.5)
        self.assertGreater(se_pos,0)
        self.assertGreater(se_neg,0)

    def test_block_bootstrap_is_deterministic(self):
        values=[1.0,.8,1.2,.9,1.1]*8
        self.assertEqual(MODULE.block_bootstrap_ci(values,42),MODULE.block_bootstrap_ci(values,42))

    def test_holm_adjustment_is_monotone_and_bounded(self):
        items=[{"p_value":.001},{"p_value":.02},{"p_value":.2}]
        MODULE.holm_adjust(items)
        adjusted=[x["holm_adjusted_p"] for x in sorted(items,key=lambda x:x["p_value"])]
        self.assertEqual(adjusted,sorted(adjusted))
        self.assertTrue(all(0<=x<=1 for x in adjusted))

if __name__=="__main__":
    unittest.main()
