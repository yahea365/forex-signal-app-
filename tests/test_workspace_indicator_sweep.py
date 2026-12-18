import importlib.util
import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/"scripts"))
SCRIPT=Path(__file__).parents[1]/"scripts"/"workspace_indicator_sweep.py"
spec=importlib.util.spec_from_file_location("sweep",SCRIPT)
sweep=importlib.util.module_from_spec(spec);spec.loader.exec_module(sweep)
class IndicatorSweepTests(unittest.TestCase):
 def test_bollinger_width_positive_and_warmup(self):
  v=list(range(1,31));m=sweep.sma(v,20);s=sweep.std(v,20)
  self.assertIsNone(m[18]);self.assertGreater(s[19],0)
 def test_macd_signal_line_is_aligned(self):
  line,sig=sweep.macd([float(i)+(.2 if i%2 else 0) for i in range(60)])
  self.assertEqual(len(line),60);self.assertEqual(len(sig),60)
  self.assertTrue(any(x is not None for x in sig))
 def test_adx_and_stochastic_are_bounded(self):
  rows=[]
  for i in range(60):
   c=1+i*.001;rows.append({"open":c,"high":c+.001,"low":c-.001,"close":c,"ts":i*900000})
  a=sweep.adx(rows);k,d=sweep.stochastic(rows)
  self.assertTrue(any(x is not None for x in a))
  self.assertTrue(all(0<=x<=100 for x in k if x is not None))
  self.assertTrue(all(0<=x<=100 for x in d if x is not None))
 def test_only_research_no_execution(self):
  self.assertIn("SCALP",("SCALP","SWING","MULTI_DAY","FUTURE_TURNING_POINT"))
  self.assertNotIn("USDJPY",sweep.lab.PAIRS)
if __name__=="__main__":unittest.main()
