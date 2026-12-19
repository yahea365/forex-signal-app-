import importlib.util
import unittest
from pathlib import Path
SCRIPT=Path(__file__).parents[1]/"scripts"/"workspace_four_family_lab.py"
spec=importlib.util.spec_from_file_location("lab",SCRIPT)
lab=importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)
class ResearchLabTests(unittest.TestCase):
 def test_ema_warmup_and_value(self):
  out=lab.ema([1,2,3,4],3)
  self.assertEqual(out[:2],[None,None]);self.assertEqual(out[2],2)
 def test_resample_requires_full_contiguous_bucket(self):
  rows=[]
  for i in range(4):
   t=i*900000;b={"ts":t,"open":1+i*.001,"high":1.01+i*.001,"low":.99+i*.001,"close":1+i*.001}
   a={**b,"open":b["open"]+.0001,"high":b["high"]+.0001,"low":b["low"]+.0001,"close":b["close"]+.0001};rows.append((b,a))
  self.assertEqual(len(lab.resample(rows,"H1")),1);self.assertEqual(len(lab.resample(rows[:3],"H1")),0)
 def test_long_trade_uses_ask_entry_and_worst_case(self):
  pairs=[]
  for i in range(8):
   b={"ts":i*900000,"open":1.0,"high":1.002,"low":.998,"close":1.0}
   a={"ts":i*900000,"open":1.0002,"high":1.0022,"low":.9982,"close":1.0002};pairs.append((b,a))
  ts=lab.simulate(pairs,[0,1,0,0,0,0,0,0],[.001]*8,.0001,{"commission_rt_pips":0,"slippage_rt_pips":0,"swap_pips_per_day":0},2,1,1,0,7)
  self.assertEqual(len(ts),1);self.assertEqual(ts[0]["reason"],"AMBIGUOUS_WORST_CASE");self.assertLessEqual(ts[0]["net_pips"],0)
 def test_hold_bars_counts_entry_bar_as_first_bar(self):
  pairs=[]
  for i in range(8):
   b={"ts":i*900000,"open":1.0,"high":1.0004,"low":.9999,"close":1.0001}
   a={"ts":i*900000,"open":1.0002,"high":1.0006,"low":1.0001,"close":1.0003}
   pairs.append((b,a))
  costs={"commission_rt_pips":0,"slippage_rt_pips":0,"swap_pips_per_day":0}
  trades=lab.simulate(pairs,[0,1,0,0,0,0,0,0],[.001]*8,.0001,costs,2,1,10,0,7)
  self.assertEqual(len(trades),1)
  self.assertEqual(trades[0]["entry_ts"],2*900000)
  self.assertEqual(trades[0]["exit_ts"],3*900000)
 def test_open_trade_is_closed_inside_its_walk_forward_fold(self):
  pairs=[]
  for i in range(10):
   b={"ts":i*900000,"open":1.0,"high":1.0004,"low":.9999,"close":1.0001}
   a={"ts":i*900000,"open":1.0002,"high":1.0006,"low":1.0001,"close":1.0003}
   pairs.append((b,a))
  costs={"commission_rt_pips":0,"slippage_rt_pips":0,"swap_pips_per_day":0}
  trades=lab.simulate(pairs,[0,0,0,0,0,1,0,0,0,0],[.001]*10,.0001,costs,5,1,10,0,7)
  self.assertEqual(len(trades),1)
  self.assertEqual(trades[0]["entry_ts"],6*900000)
  self.assertEqual(trades[0]["exit_ts"],6*900000)
 def test_long_stop_gap_fills_at_worse_bar_open(self):
  pairs=[]
  for i in range(6):
   b={"ts":i*900000,"open":1.0,"high":1.0004,"low":.9999,"close":1.0001}
   a={"ts":i*900000,"open":1.0002,"high":1.0006,"low":1.0001,"close":1.0003}
   pairs.append((b,a))
  pairs[3]=({"ts":3*900000,"open":.998,"high":.999,"low":.9975,"close":.9985},
            {"ts":3*900000,"open":.9982,"high":.9992,"low":.9977,"close":.9987})
  costs={"commission_rt_pips":0,"slippage_rt_pips":0,"swap_pips_per_day":0}
  trades=lab.simulate(pairs,[0,1,0,0,0,0],[.001]*6,.0001,costs,3,1,10,0,5)
  self.assertEqual(len(trades),1)
  self.assertEqual(trades[0]["reason"],"SL_GAP")
  self.assertAlmostEqual(trades[0]["gross_pips"],-22.0)
 def test_flat_bars_are_excluded_from_alignment(self):
  b={"ts":1,"open":1.0,"high":1.0,"low":1.0,"close":1.0}
  a={"ts":1,"open":1.0001,"high":1.0001,"low":1.0001,"close":1.0001}
  self.assertEqual(lab.align([b],[a]),[])
 def test_flat_bar_retention_is_explicit_and_does_not_mutate_source(self):
  b={"ts":1,"open":1.0,"high":1.0,"low":1.0,"close":1.0}
  a={"ts":1,"open":1.0001,"high":1.0001,"low":1.0001,"close":1.0001}
  kept=lab.align([b],[a],include_flat=True)
  self.assertEqual(len(kept),1)
  self.assertEqual(kept[0][0]["open"],1.0)
  self.assertEqual(b["high"],b["low"])
 def test_metrics_preserve_ordered_net_trade_returns(self):
  trades=[{"net_pips":2.0,"gross_pips":2.5,"reason":"TP","entry_spread_pips":.5},{"net_pips":-1.0,"gross_pips":-.5,"reason":"SL","entry_spread_pips":.5}]
  result=lab.metrics(trades)
  self.assertEqual(result["trade_net_pips"],[2.0,-1.0])
  self.assertEqual(result["trades"],2)
 def test_execution_disabled_and_unverified_usdjpy_excluded(self):
  self.assertNotIn("USDJPY",lab.PAIRS)
  self.assertEqual(lab.FAMILIES,("SCALP","SWING","MULTI_DAY","FUTURE_TURNING_POINT"))
if __name__=="__main__":unittest.main()
