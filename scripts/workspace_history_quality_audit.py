#!/usr/bin/env python3
"""Independent raw paired-FX CSV integrity/provenance audit; reports, never repairs data."""
import csv, json, math, statistics
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
HISTORY=ROOT/"history"
OUT=ROOT/"research-artifacts"/"raw_history_quality_audit.json"
SOURCES={
 "EURUSD":{"bid":"eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv","ask":"eurusd-m15-ask-2y.csv","pip":.0001},
 "GBPUSD":{"bid":"gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv","ask":"gbpusd-m15-ask-2y.csv","pip":.0001},
}
def read_rows(path):
 rows=[]; malformed=0
 with path.open(newline="",encoding="utf-8") as f:
  for row in csv.DictReader(f):
   try:
    x={"ts":int(row.get("timestamp") or row.get("ts")),**{k:float(row[k]) for k in ("open","high","low","close")}}
    if x["ts"]<=0 or not all(math.isfinite(x[k]) for k in ("open","high","low","close")):raise ValueError()
    rows.append(x)
   except (ValueError,TypeError,KeyError):malformed+=1
 return rows,malformed
def audit_file(path,pip):
 rows,bad=read_rows(path);sorted_rows=sorted(rows,key=lambda x:x["ts"])
 times=[r["ts"] for r in rows];dupes=len(times)-len(set(times))
 invalid_ohlc=sum(r["high"]<max(r["open"],r["close"],r["low"]) or r["low"]>min(r["open"],r["close"],r["high"]) for r in rows)
 flat=[r["open"]==r["high"]==r["low"]==r["close"] for r in sorted_rows]
 streaks=[];run=0
 for isflat in flat:
  if isflat:run+=1
  elif run:streaks.append(run);run=0
 if run:streaks.append(run)
 gaps=[b["ts"]-a["ts"] for a,b in zip(sorted_rows,sorted_rows[1:])]
 spreads=[] # only pair audit can calculate
 return {"rows":len(rows),"malformed_rows":bad,"duplicate_timestamps":dupes,"invalid_ohlc_rows":invalid_ohlc,
 "flat_rows":sum(flat),"flat_ratio":sum(flat)/len(flat) if flat else None,"max_consecutive_flat_m15":max(streaks,default=0),
 "flat_streaks_over_4_bars":sum(n>4 for n in streaks),"non_15m_intervals":sum(g!=900000 for g in gaps),
 "coverage_start_ms":sorted_rows[0]["ts"] if sorted_rows else None,"coverage_end_ms":sorted_rows[-1]["ts"] if sorted_rows else None,
 "status":"REVIEW_REQUIRED" if bad or dupes or invalid_ohlc or (flat and sum(flat)/len(flat)>.05) else "PRELIMINARY_PASS"}
def run():
 result={"research_only":True,"execution_enabled":False,"raw_files_audited":{},"paired_spread_audit":{},"limitations":["Flat bars are flagged, not automatically removed; provider-origin and market-session explanation remains unresolved.","This is a structural audit only, not validation of vendor authenticity, tick-level accuracy, or executable broker prices."]}
 for sym,files in SOURCES.items():
  result["raw_files_audited"][sym]={}
  for side,name in files.items():
   if side=="pip":continue
   path=HISTORY/name
   result["raw_files_audited"][sym][side]=audit_file(path,files["pip"]) if path.exists() else {"status":"MISSING","file":name}
  b,a=result["raw_files_audited"][sym]["bid"],result["raw_files_audited"][sym]["ask"]
  result["paired_spread_audit"][sym]={"matched_timestamp_count":None,"crossed_close_count":None,"median_close_spread_pips":None,"p95_close_spread_pips":None}
  if b.get("status")=="MISSING" or a.get("status")=="MISSING":continue
  bid,_=read_rows(HISTORY/files["bid"]);ask,_=read_rows(HISTORY/files["ask"])
  bm={x["ts"]:x for x in bid};am={x["ts"]:x for x in ask};common=sorted(set(bm)&set(am))
  sp=[(am[t]["close"]-bm[t]["close"])/files["pip"] for t in common]
  result["paired_spread_audit"][sym]={"matched_timestamp_count":len(common),"crossed_close_count":sum(x<0 for x in sp),
    "median_close_spread_pips":statistics.median(sp) if sp else None,
    "p95_close_spread_pips":sorted(sp)[min(len(sp)-1,math.ceil(.95*len(sp))-1)] if sp else None}
 result["overall_status"]="REVIEW_REQUIRED" if any(v.get("status") not in ("PRELIMINARY_PASS",) for pair in result["raw_files_audited"].values() for v in pair.values()) or any(v.get("crossed_close_count",0)>0 for v in result["paired_spread_audit"].values()) else "PRELIMINARY_PASS"
 OUT.parent.mkdir(exist_ok=True);OUT.write_text(json.dumps(result,indent=2),encoding="utf-8")
 print(json.dumps({"overall_status":result["overall_status"],"symbols":list(SOURCES)},indent=2))
if __name__=="__main__":run()
