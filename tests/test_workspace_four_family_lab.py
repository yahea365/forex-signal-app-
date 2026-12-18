import importlib.util
from pathlib import Path
SCRIPT=Path(__file__).parents[1]/"scripts"/"workspace_four_family_lab.py"
spec=importlib.util.spec_from_file_location("lab",SCRIPT);lab=importlib.util.module_from_spec(spec);spec.loader.exec_module(lab)
def test_ema_warmup_and_value():
 out=lab.ema([1,2,3,4],3);assert out[:2]==[None,None];assert out[2]==2
def test_resample_requires_full_contiguous_bucket():
 rows=[]
 for i in range(4):
  t=i*900000;b={"ts":t,"open":1+i*.001,"high":1.01+i*.001,"low":.99+i*.001,"close":1+i*.001}
  a={**b,"open":b["open"]+.0001,"high":b["high"]+.0001,"low":b["low"]+.0001,"close":b["close"]+.0001};rows.append((b,a))
 assert len(lab.resample(rows,"H1"))==1;assert len(lab.resample(rows[:3],"H1"))==0
def test_long_trade_uses_ask_entry_and_worst_case():
 pairs=[]
 for i in range(8):
  b={"ts":i*900000,"open":1.0,"high":1.002,"low":.998,"close":1.0}
  a={"ts":i*900000,"open":1.0002,"high":1.0022,"low":.9982,"close":1.0002};pairs.append((b,a))
 sig=[0,1,0,0,0,0,0,0];aa=[.001]*8
 ts=lab.simulate(pairs,sig,aa,.0001,{"commission_rt_pips":0,"slippage_rt_pips":0,"swap_pips_per_day":0},2,1,1,0,7)
 assert len(ts)==1 and ts[0]["reason"]=="AMBIGUOUS_WORST_CASE" and ts[0]["net_pips"]<=0
def test_execution_disabled_and_unverified_usdjpy_excluded():
 assert "USDJPY" not in lab.PAIRS
 assert lab.FAMILIES==("SCALP","SWING","MULTI_DAY","FUTURE_TURNING_POINT")
