import unittest
from scripts.workspace_family_first_runner import FAMILY_TIMEFRAME, FAMILY_TIMEFRAMES, STRATEGIES
class SingleFamilyRunnerTests(unittest.TestCase):
 def test_four_families_are_separately_selectable(self):
  self.assertEqual(set(FAMILY_TIMEFRAME),{"SCALP","SWING","MULTI_DAY","FUTURE_TURNING_POINT"})
 def test_each_invocation_has_its_own_strategy_list(self):
  self.assertTrue(all(STRATEGIES[f] for f in FAMILY_TIMEFRAME))
  self.assertEqual(FAMILY_TIMEFRAMES["SWING"],("H4","D1"))
  self.assertEqual(FAMILY_TIMEFRAMES["MULTI_DAY"],("H4","D1"))
  self.assertEqual(FAMILY_TIMEFRAMES["FUTURE_TURNING_POINT"],("H1","H4"))
  self.assertNotEqual(STRATEGIES["SCALP"],STRATEGIES["SWING"])
 def test_runner_does_not_contain_execution_approval(self):
  import inspect
  from scripts import workspace_family_first_runner as runner
  source=inspect.getsource(runner)
  self.assertIn("research_only",source)
  self.assertIn("promotion_allowed",source)
  self.assertIn("RESEARCH_ONLY_NO_HOLDOUT",source)
if __name__=="__main__":unittest.main()
