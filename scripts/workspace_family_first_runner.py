#!/usr/bin/env python3
"""Run exactly one Workspace signal family per invocation; research-only."""
from __future__ import annotations
import argparse, json, hashlib, statistics, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import workspace_four_family_lab as lab
import workspace_indicator_sweep as sweep
OUT=ROOT/"research-artifacts"
FAMILY_TIMEFRAMES={"SCALP":("M15",),"SWING":("H4","D1"),"MULTI_DAY":("H4","D1"),"FUTURE_TURNING_POINT":("H1","H4")}
FAMILY_TIMEFRAME=FAMILY_TIMEFRAMES
STRATEGIES={
 "SCALP":["EMA_CROSS","BB_MEAN_REVERT","BB_SQUEEZE_BREAK","STOCH_TREND","RSI_REVERSAL","MACD_TREND","PRICE_BREAKOUT","RSI_DIVERGENCE","DIVERGENCE_CONFLUENCE"],
 "SWING":["EMA_PULLBACK","EMA_50_100_STACK","BASE_150_365","MACD_TREND","STOCH_TREND","ADX_DI_TREND","FIB_PULLBACK","PRICE_BREAKOUT","EMA_CROSS","BB_MEAN_REVERT","ICHIMOKU_TREND","DIVERGENCE_CONFLUENCE"],
 "MULTI_DAY":["EMA_50_100_STACK","BASE_150_365","MACD_TREND","ADX_DI_TREND","EMA_PULLBACK","PRICE_BREAKOUT","FIB_PULLBACK","EMA_CROSS","ICHIMOKU_TREND"],
 "FUTURE_TURNING_POINT":["BB_MEAN_REVERT","RSI_REVERSAL","FIB_PULLBACK","STOCH_TREND","PRICE_BREAKOUT","EMA_PULLBACK","RSI_DIVERGENCE","DIVERGENCE_CONFLUENCE"]}
PARAMS=[
 {"fast":9,"slow":21,"trend":200,"rsi_low":30,"rsi_high":70,"lookback":20,"fib":.618,"hold":4,"sl":1.2,"rr":1.5},
 {"fast":5,"slow":20,"trend":200,"rsi_low":25,"rsi_high":75,"lookback":30,"fib":.5,"hold":8,"sl":1.5,"rr":1.8},
 {"fast":12,"slow":26,"trend":150,"rsi_low":35,"rsi_high":65,"lookback":50,"fib":.382,"hold":16,"sl":1.8,"rr":2.0}]
def run_family(family):
 report={"schema_version":"1.0","research_only":True,"execution_enabled":False,"family":family,
  "timeframes_by_symbol":list(FAMILY_TIMEFRAMES[family]),"results":[],"data_audit":[],"holdout_used":False,
  "methodology":"Only this family is run per invocation. Closed-bar signal; next-bar bid/ask execution; stop-first ambiguous same-bar outcome; chronological three-fold walk-forward; cost cases are sensitivity assumptions; all tested configurations and failures are retained.",
  "limitations":["No verified M1/M5 source; scalp currently limited to M15 proxy, not a genuine tick/M1 scalp test.",
  "Raw source provenance and flat-bar issue remain unresolved; current results cannot be promoted.",
  "No broker-confirmed commission, slippage, swap, USDJPY data, aligned DXY/news feed or locked holdout."]}
 for sym,(bf,af,pip) in lab.PAIRS.items():
  bid=lab.read_csv(lab.HISTORY/bf);ask=lab.read_csv(lab.HISTORY/af)
  audit=lab.audit_pair(sym,bid,ask);pairs=lab.align(bid,ask)
  audit["flat_rows_excluded_from_backtest"]=audit["matched_rows"]-len(pairs)
  report["data_audit"].append(audit)
  if not audit["valid"] or len(pairs)<5000:
   report["limitations"].append(f"{sym}: data integrity/coverage failed; results blocked.")
   continue
  for tf in FAMILY_TIMEFRAMES[family]:
   data=lab.resample(pairs,tf)
   for strategy in STRATEGIES[family]:
    for pi,p in enumerate(PARAMS):
     sig,atr=sweep.signals(data,family,strategy,p)
     for cost in lab.COST_CASES:
      folds=[];n=len(data);warm=int(n*.2);fold=max(1,int(n*.2))
      for fi in range(3):
       st=warm+fi*fold;en=min(n,warm+(fi+1)*fold)
       ts=lab.simulate(data,sig,atr,pip,cost,p["hold"],p["sl"],p["rr"],st,en,3.0)
       folds.append(lab.metrics(ts))
      vals=[x["expectancy_pips"] for x in folds if x["expectancy_pips"] is not None]
      report["results"].append({"symbol":sym,"family":family,"timeframe":tf,"strategy":strategy,
       "param_id":f"P{pi+1}","params":p,"cost_case":cost["name"],"folds":folds,
       "trade_count":sum(x["trades"] for x in folds),
       "mean_fold_expectancy_pips":statistics.mean(vals) if vals else None,
       "all_folds_positive":len(folds)==3 and all((x["expectancy_pips"] or 0)>0 and x["trades"]>=5 for x in folds),
       "status":"RESEARCH_ONLY_NO_HOLDOUT"})
 report["summary"]={"family":family,"test_rows":len(report["results"]),
  "positive_all_folds":sum(x["all_folds_positive"] and x["trade_count"]>=30 for x in report["results"]),
  "holdout_used":False,"promotion_allowed":False}
 payload=json.dumps(report,ensure_ascii=False,indent=2);report["sha256"]=hashlib.sha256(payload.encode()).hexdigest()
 OUT.mkdir(exist_ok=True);path=OUT/f"family_{family.lower()}_research.json"
 path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps(report["summary"]|{"file":str(path),"sha256":report["sha256"]},indent=2))
 return report
def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument("--family",choices=tuple(FAMILY_TIMEFRAME),required=True)
 args=parser.parse_args();run_family(args.family)
if __name__=="__main__":main()
