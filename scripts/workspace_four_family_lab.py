#!/usr/bin/env python3
"""Isolated four-family FX research lab. No imports from live signal engines; no orders."""
from __future__ import annotations
import csv, json, math, statistics, hashlib
from pathlib import Path
from collections import defaultdict
ROOT=Path(__file__).resolve().parents[1]; HISTORY=ROOT/"history"; OUT=ROOT/"research-artifacts"
PAIRS={"EURUSD":("eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv","eurusd-m15-ask-2y.csv",.0001),
"GBPUSD":("gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv","gbpusd-m15-ask-2y.csv",.0001)}
FRAMES={"M15":900000,"H1":3600000,"H4":14400000,"D1":86400000}
COST_CASES=({"name":"optimistic_sensitivity","commission_rt_pips":0.0,"slippage_rt_pips":.5,"swap_pips_per_day":0.0},
{"name":"moderate_sensitivity","commission_rt_pips":.7,"slippage_rt_pips":1.0,"swap_pips_per_day":.5},
{"name":"stress_sensitivity","commission_rt_pips":1.5,"slippage_rt_pips":2.0,"swap_pips_per_day":1.0})
FAMILIES=("SCALP","SWING","MULTI_DAY","FUTURE_TURNING_POINT")
def read_csv(path):
 rows=[]
 with path.open(newline="",encoding="utf-8") as f:
  for r in csv.DictReader(f):
   try:x={"ts":int(r.get("timestamp") or r.get("ts")),**{k:float(r[k]) for k in ("open","high","low","close")}}
   except (TypeError,ValueError,KeyError):continue
   if x["ts"]>0 and all(math.isfinite(x[k]) and x[k]>0 for k in ("open","high","low","close")) and x["high"]>=max(x["open"],x["close"],x["low"]) and x["low"]<=min(x["open"],x["close"],x["high"]):rows.append(x)
 return sorted(rows,key=lambda x:x["ts"])
def percentile(v,p):
 if not v:return None
 a=sorted(v);return a[min(len(a)-1,max(0,math.ceil(p*len(a))-1))]
def audit_pair(sym,bid,ask):
 bm={r["ts"]:r for r in bid};am={r["ts"]:r for r in ask};common=sorted(set(bm)&set(am))
 crossed=[t for t in common if any(am[t][k]<bm[t][k] for k in ("open","high","low","close"))]
 gaps=sum(y-x!=900000 for x,y in zip(common,common[1:]));flat=sum(r["high"]==r["low"]==r["open"]==r["close"] for r in bid)
 ask_flat=sum(r["high"]==r["low"]==r["open"]==r["close"] for r in ask)
 flat_ratio=flat/len(bid) if bid else 1.0
 spreads=[(am[t]["close"]-bm[t]["close"])/PAIRS[sym][2] for t in common]
 return {"symbol":sym,"bid_rows":len(bid),"ask_rows":len(ask),"matched_rows":len(common),"coverage_start_ms":common[0] if common else None,
 "coverage_end_ms":common[-1] if common else None,"m15_gaps":gaps,"flat_bid_bars":flat,"flat_ask_bars":ask_flat,"flat_bid_ratio":flat_ratio,"crossed_ask_bid_bars":len(crossed),
 "median_close_spread_pips":statistics.median(spreads) if spreads else None,"p95_close_spread_pips":percentile(spreads,.95) if spreads else None,
 "data_quality_status":"REVIEW_FLAT_BAR_RATE" if flat_ratio>.05 else "PASS_PRELIMINARY","valid":bool(len(common)>1000 and not crossed)}
def align(bid,ask,include_flat=False):
 bm={r["ts"]:r for r in bid};am={r["ts"]:r for r in ask}
 out=[]
 for t in sorted(set(bm)&set(am)):
  b,a=bm[t],am[t]
  if not all(a[k]>=b[k] for k in ("open","high","low","close")):continue
  # Default excludes flat bars; sensitivity mode retains observed flat OHLC unchanged.
  if not include_flat and (b["open"]==b["high"]==b["low"]==b["close"] or a["open"]==a["high"]==a["low"]==a["close"]):continue
  out.append((b,a))
 return out
def resample(pairs,tf):
 step=FRAMES[tf]
 if tf=="M15":return pairs
 expected=step//900000;buckets=defaultdict(list)
 for b,a in pairs:buckets[(b["ts"]//step)*step].append((b,a))
 out=[]
 for start,items in sorted(buckets.items()):
  items.sort(key=lambda z:z[0]["ts"])
  if len(items)!=expected or any(items[i][0]["ts"]-items[i-1][0]["ts"]!=900000 for i in range(1,len(items))):continue
  def agg(side):
   rr=[x[side] for x in items]
   return {"ts":start,"open":rr[0]["open"],"high":max(x["high"] for x in rr),"low":min(x["low"] for x in rr),"close":rr[-1]["close"]}
  out.append((agg(0),agg(1)))
 return out
def ema(v,n):
 if len(v)<n:return [None]*len(v)
 out=[None]*(n-1);x=sum(v[:n])/n;out.append(x);a=2/(n+1)
 for z in v[n:]:x=a*z+(1-a)*x;out.append(x)
 return out
def rsi(v,n=14):
 out=[None]*len(v);g=[];l=[]
 for i in range(1,len(v)):
  d=v[i]-v[i-1];g.append(max(0,d));l.append(max(0,-d))
  if i>=n:
   ag=sum(g[i-n:i])/n;al=sum(l[i-n:i])/n
   out[i]=100 if al==0 and ag>0 else 50 if al==0 else 100-100/(1+ag/al)
 return out
def atr(rows,n=14):
 out=[None]*len(rows);tr=[]
 for i,x in enumerate(rows):
  z=x["high"]-x["low"] if i==0 else max(x["high"]-x["low"],abs(x["high"]-rows[i-1]["close"]),abs(x["low"]-rows[i-1]["close"]))
  tr.append(z)
  if i>=n-1:out[i]=sum(tr[i-n+1:i+1])/n
 return out
def signal_series(family,pairs,fast=12,slow=26,rsi_low=30,rsi_high=70,lookback=20,fib=.618):
 bid=[x[0] for x in pairs];c=[x["close"] for x in bid];h=[x["high"] for x in bid];l=[x["low"] for x in bid]
 ef=ema(c,fast);es=ema(c,slow);rr=rsi(c);aa=atr(bid);sig=[0]*len(c)
 for i in range(max(slow+2,lookback+2),len(c)-1):
  if aa[i] is None or aa[i]<=0 or ef[i] is None or es[i] is None or rr[i] is None:continue
  side=0
  if family=="SCALP":
   if ef[i]>es[i] and ef[i-1]<=es[i-1] and rr[i]>=50:side=1
   elif ef[i]<es[i] and ef[i-1]>=es[i-1] and rr[i]<=50:side=-1
  elif family=="SWING":
   if ef[i]>es[i] and l[i]<=ef[i]+.15*aa[i] and c[i]>ef[i] and c[i]>bid[i]["open"]:side=1
   elif ef[i]<es[i] and h[i]>=ef[i]-.15*aa[i] and c[i]<ef[i] and c[i]<bid[i]["open"]:side=-1
  elif family=="MULTI_DAY":
   if c[i]>max(h[i-lookback:i]) and ef[i]>es[i]:side=1
   elif c[i]<min(l[i-lookback:i]) and ef[i]<es[i]:side=-1
  elif family=="FUTURE_TURNING_POINT":
   hi=max(h[i-lookback:i]);lo=min(l[i-lookback:i]);swing=hi-lo
   fib_buy=hi-fib*swing;fib_sell=lo+fib*swing
   if swing>=3*aa[i] and rr[i]<=rsi_low and l[i]<=fib_buy+.10*aa[i] and c[i]>fib_buy and c[i]>bid[i]["open"]:side=1
   elif swing>=3*aa[i] and rr[i]>=rsi_high and h[i]>=fib_sell-.10*aa[i] and c[i]<fib_sell and c[i]<bid[i]["open"]:side=-1
  sig[i]=side
 return sig,aa
def simulate(pairs,signals,atrs,pip,cost,hold_bars,sl_atr,rr_multiple,start,end,max_entry_spread_pips=None):
 trades=[];i=max(start,1)
 while i<min(end-1,len(pairs)-1):
  side=signals[i]
  if not side or atrs[i] is None:i+=1;continue
  ei=i+1;b0,a0=pairs[ei]
  entry_spread=(a0["open"]-b0["open"])/pip
  if max_entry_spread_pips is not None and entry_spread>max_entry_spread_pips:i+=1;continue
  entry=a0["open"] if side>0 else b0["open"]
  risk=max(atrs[i]*sl_atr,pip*3);stop=entry-side*risk;target=entry+side*risk*rr_multiple
  xi=min(ei+max(1,hold_bars)-1,end-1,len(pairs)-1);exit_price=None;reason="TIME";amb=False
  for j in range(ei,xi+1):
   b,a=pairs[j];lo,hi=(b["low"],b["high"]) if side>0 else (a["low"],a["high"])
   sh=lo<=stop if side>0 else hi>=stop;th=hi>=target if side>0 else lo<=target
   exit_open=b["open"] if side>0 else a["open"]
   stop_gap=(side>0 and exit_open<stop) or (side<0 and exit_open>stop)
   if sh and th:amb=True;exit_price=exit_open if stop_gap else stop;reason="AMBIGUOUS_WORST_CASE";break
   if sh:exit_price=exit_open if stop_gap else stop;reason="SL_GAP" if stop_gap else "SL";break
   if th:exit_price=target;reason="TP";break
  if exit_price is None:
   b,a=pairs[xi];exit_price=b["close"] if side>0 else a["close"]
  gross=side*(exit_price-entry)/pip;days=max(0,(pairs[xi][0]["ts"]-pairs[ei][0]["ts"])/86400000)
  net=gross-cost["commission_rt_pips"]-cost["slippage_rt_pips"]-cost["swap_pips_per_day"]*days
  trades.append({"side":side,"entry_ts":b0["ts"],"exit_ts":pairs[xi][0]["ts"],"gross_pips":gross,"net_pips":net,"reason":reason,"ambiguous":amb,"entry_spread_pips":entry_spread})
  i=max(i+1,xi+1)
 return trades
def metrics(ts):
 if not ts:return {"trades":0,"win_rate":None,"expectancy_pips":None,"profit_factor":None,"max_drawdown_pips":None}
 v=[x["net_pips"] for x in ts];w=[x for x in v if x>0];loss=[x for x in v if x<0];eq=peak=dd=0
 for x in v:eq+=x;peak=max(peak,eq);dd=max(dd,peak-eq)
 return {"trades":len(v),"win_rate":len(w)/len(v),"expectancy_pips":statistics.mean(v),
 "profit_factor":sum(w)/abs(sum(loss)) if loss else None,"max_drawdown_pips":dd,
 "gross_expectancy_pips":statistics.mean(x["gross_pips"] for x in ts),"ambiguous_bars":sum(x["reason"]=="AMBIGUOUS_WORST_CASE" for x in ts),"stop_gap_fills":sum(x["reason"]=="SL_GAP" for x in ts),"mean_entry_spread_pips":statistics.mean(x["entry_spread_pips"] for x in ts),"trade_net_pips":v}
def experiment(sym,pairs,pip,tf,family):
    cfgs=[
        {"fast":8,"slow":21,"rsi_low":30,"rsi_high":70,"lookback":16,"fib":.382,"hold":4,"sl":1.2,"rr":1.5},
        {"fast":12,"slow":26,"rsi_low":32,"rsi_high":68,"lookback":20,"fib":.5,"hold":8,"sl":1.5,"rr":1.8},
        {"fast":20,"slow":50,"rsi_low":35,"rsi_high":65,"lookback":30,"fib":.618,"hold":16,"sl":1.8,"rr":2.0}
    ]
    n=len(pairs)
    warm=max(100,int(n*.20))
    fold=max(1,int(n*.20))
    rows=[]
    for ci,cfg in enumerate(cfgs):
        sig,aa=signal_series(family,pairs,**{k:cfg[k] for k in ("fast","slow","rsi_low","rsi_high","lookback","fib")})
        for cost in COST_CASES:
            for spread_cap in (1.5,3.0,None):
                fs=[]
                for fi in range(3):
                    st=warm+fi*fold
                    en=min(n,warm+(fi+1)*fold)
                    trades=simulate(pairs,sig,aa,pip,cost,cfg["hold"],cfg["sl"],cfg["rr"],st,en,spread_cap)
                    fs.append(metrics(trades))
                valid=[x["expectancy_pips"] for x in fs if x["expectancy_pips"] is not None]
                rows.append({
                    "symbol":sym,"family":family,"timeframe":tf,
                    "config_id":f"C{ci+1}","config":cfg,
                    "cost_case":cost["name"],"max_entry_spread_pips":spread_cap,
                    "folds":fs,
                    "walk_forward_expectancy_pips":statistics.mean(valid) if valid else None,
                    "walk_forward_trades":sum(x["trades"] for x in fs)
                })
    eligible=[
        x for x in rows
        if x["walk_forward_trades"]>=30
        and x["walk_forward_expectancy_pips"] is not None
        and all((f["expectancy_pips"] or 0)>0 and f["trades"]>=5 for f in x["folds"])
    ]
    eligible.sort(key=lambda x:(x["walk_forward_expectancy_pips"],x["walk_forward_trades"]),reverse=True)
    for x in rows:
        x["candidate_status"]="SHORTLIST" if x in eligible[:1] else "REJECT_OR_INSUFFICIENT"
    return rows
def main():
 OUT.mkdir(exist_ok=True);report={"schema_version":"1.0","research_only":True,"execution_enabled":False,
 "methodology":"Closed M15 paired bid/ask history; complete contiguous resampling; signal on closed bar and entry next open; same-bar SL/TP resolved stop-first; three chronological walk-forward test folds. Spread is embedded in bid/ask; commission/slippage/swap are explicit sensitivity assumptions, not broker-verified costs.",
 "data_audit":[],"results":[],"limitations":[]}
 for sym,(bf,af,pip) in PAIRS.items():
  bid=read_csv(HISTORY/bf);ask=read_csv(HISTORY/af);audit=audit_pair(sym,bid,ask);pairs=align(bid,ask)
  audit["flat_rows_excluded_from_backtest"]=audit["matched_rows"]-len(pairs)
  audit["rows_after_flat_exclusion"]=len(pairs)
  report["data_audit"].append(audit)
  if not audit["valid"] or len(pairs)<5000:report["limitations"].append(f"{sym}: history failed integrity/coverage threshold; no ranking accepted.");continue
  for family in FAMILIES:
   tf={"SCALP":"M15","SWING":"H1","MULTI_DAY":"H4","FUTURE_TURNING_POINT":"H1"}[family]
   report["results"].extend(experiment(sym,resample(pairs,tf),pip,tf,family))
 report["limitations"] += ["USDJPY excluded: no verified paired bid/ask history in repository; pip/tick-value contract remains unverified.",
 "No broker-verified commission, slippage distribution or swap schedule is present; cost cases are sensitivity assumptions only. CSV provider provenance is also unverified. No strategy is approved for live use.",
 "M5 history is absent; SCALP evaluated on M15 only. No aligned DXY series or timestamped economic-news event dataset is included.",
 "The paired source contains a material flat-bar fraction; these bars are not silently deleted and must be traced to provider provenance before operational use. The predeclared grid is exploratory, not proof of high win rate; multiple-testing and regime drift remain."]
 payload=json.dumps(report,ensure_ascii=False,indent=2);digest=hashlib.sha256(payload.encode()).hexdigest();report["report_sha256"]=digest
 (OUT/"four_family_research_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps({"data_audit":report["data_audit"],"experiments":len(report["results"]),
 "shortlists":sum(x["candidate_status"]=="SHORTLIST" for x in report["results"]),"limitations":report["limitations"],"sha256":digest},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
