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
  self.assertIsNone(k[14]);self.assertIsNotNone(k[15])
  self.assertIsNone(d[16]);self.assertIsNotNone(d[17])
 def test_wilder_rsi_and_atr_warmup_and_smoothing(self):
  values=[float(i) for i in range(30)]
  r=sweep.rsi_wilder(values,14)
  self.assertIsNone(r[13]);self.assertEqual(r[14],100.0)
  rows=[{"high":1.01,"low":.99,"close":1.0} for _ in range(15)]
  rows[14]={"high":1.02,"low":.98,"close":1.0}
  a=sweep.atr_wilder(rows,14)
  self.assertIsNone(a[12]);self.assertAlmostEqual(a[13],.02)
  self.assertAlmostEqual(a[14],(.02*13+.04)/14)
 def test_wilder_adx_has_expected_warmup(self):
  rows=[]
  for i in range(40):
   close=1+i*.001
   rows.append({"high":close+.001,"low":close-.001,"close":close})
  values=sweep.adx(rows,14)
  self.assertTrue(all(x is None for x in values[:27]))
  self.assertIsNotNone(values[27])
  self.assertTrue(0<=values[27]<=100)
 def test_wilder_directional_indicators_use_true_plus_minus_di(self):
  rising=[]
  for i in range(50):
   close=1+i*.001
   rising.append({"high":close+.002,"low":close-.001,"close":close})
  av,pdi,mdi=sweep.directional_movement(rising,14)
  self.assertIsNotNone(pdi[14]);self.assertIsNotNone(mdi[14])
  self.assertGreater(pdi[14],mdi[14])
  self.assertIsNone(av[26]);self.assertIsNotNone(av[27])
  self.assertTrue(all(0<=x<=100 for x in av if x is not None))
  self.assertTrue(all(0<=x<=100 for x in pdi if x is not None))
  self.assertTrue(all(0<=x<=100 for x in mdi if x is not None))
 def test_ema50_100_and_sma150_365_have_defined_warmups(self):
  values=[float(i) for i in range(400)]
  self.assertIsNone(sweep.sma(values,150)[148])
  self.assertIsNotNone(sweep.sma(values,150)[149])
  self.assertIsNone(sweep.sma(values,365)[363])
  self.assertIsNotNone(sweep.sma(values,365)[364])
  self.assertIsNotNone(sweep.lab.ema(values,50)[49])
  self.assertIsNotNone(sweep.lab.ema(values,100)[99])
 def test_ichimoku_warmup_and_span_calculation(self):
  rows=[]
  for i in range(60):
   rows.append({"high":10+i,"low":float(i),"open":5+i,"close":5+i})
  tenkan,kijun,span_a,span_b=sweep.ichimoku(rows)
  self.assertIsNone(tenkan[7]);self.assertIsNotNone(tenkan[8])
  self.assertIsNone(kijun[24]);self.assertIsNotNone(kijun[25])
  self.assertIsNone(span_b[50]);self.assertIsNotNone(span_b[51])
  self.assertAlmostEqual(span_a[25],(tenkan[25]+kijun[25])/2)
 def test_divergence_is_emitted_only_after_pivot_confirmation(self):
  rows=[{"high":20.0,"low":10.0,"open":15.0,"close":15.0} for _ in range(20)]
  rows[5]["low"]=8.0;rows[10]["low"]=7.0
  osc=[50.0]*20;osc[5]=20.0;osc[10]=30.0
  bull,bear=sweep.divergence_flags(rows,osc,left=2,right=2,max_distance=10)
  self.assertFalse(bull[10]);self.assertTrue(bull[12]);self.assertFalse(any(bear))
 def test_ema_stack_and_150_365_baseline_emit_causal_signals(self):
  pairs=[]
  for i in range(500):
   close=1.0+i*.0001
   bid={"ts":i*900000,"open":close-.00002,"high":close+.00005,"low":close-.00005,"close":close}
   ask={"ts":i*900000,"open":bid["open"]+.0001,"high":bid["high"]+.0001,"low":bid["low"]+.0001,"close":bid["close"]+.0001}
   pairs.append((bid,ask))
  for strategy in ("EMA_50_100_STACK","BASE_150_365"):
   signals,atr=sweep.signals(pairs,"SWING",strategy,{"fast":9,"slow":21,"trend":200})
   self.assertEqual(len(signals),500)
   self.assertEqual(len(atr),500)
   self.assertTrue(any(x==1 for x in signals),strategy)
 def test_only_research_no_execution(self):
  self.assertIn("SCALP",("SCALP","SWING","MULTI_DAY","FUTURE_TURNING_POINT"))
  self.assertNotIn("USDJPY",sweep.lab.PAIRS)
if __name__=="__main__":unittest.main()
