#!/usr/bin/env python3
"""Compare exclude-flat vs retain-flat data treatment across all four families; sensitivity only."""
from __future__ import annotations
import json, hashlib, statistics
from pathlib import Path
import workspace_four_family_lab as lab\nfrom workspace_fx_session_calendar import is_weekly_fx_closed

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"research-artifacts"/"flat_bar_sensitivity.json"
TIMEFRAMES={"SCALP":("M15",),"SWING":("H4","D1"),"MULTI_DAY":("H4","D1"),"FUTURE_TURNING_POINT":("H1","H4")}

def run():
    report={"schema_version":"1.0","research_only":True,"execution_enabled":False,
      "purpose":"Compare flat-bar retention/exclusion and a separate DST-aware weekly FX closure mask. No flat quote is presumed invalid.",
      "timeframes":TIMEFRAMES,"symbols":{},"limitations":[
       "M15 source is resampled for H1/H4/D1; no native higher-timeframe source.",
       "This compares data treatment, not provider truth; flat bars may be stale quotes, valid no-change intervals, or source artifacts.",
       "Costs remain sensitivity assumptions, not broker-calibrated fills.",
       "Weekly closure calendar is conventional Friday 17:00 to Sunday 17:00 New York; broker holidays and daily breaks are not modeled.",\n       "No untouched final holdout is used; results cannot approve a strategy."]}
    for symbol,(bid_file,ask_file,pip) in lab.PAIRS.items():
        bid=lab.read_csv(lab.HISTORY/bid_file);ask=lab.read_csv(lab.HISTORY/ask_file)
        pair_report={"raw_audit":lab.audit_pair(symbol,bid,ask),"treatments":{}}
        datasets={
          "exclude_flat":lab.align(bid,ask,include_flat=False),
          "retain_flat":lab.align(bid,ask,include_flat=True),\n          "exclude_weekly_closed_only":[pair for pair in lab.align(bid,ask,include_flat=True) if not is_weekly_fx_closed(pair[0]["ts"])]}
        for treatment,pairs in datasets.items():
            item={"aligned_rows":len(pairs),"weekly_closed_rows_removed":len(lab.align(bid,ask,include_flat=True))-len(pairs) if treatment=="exclude_weekly_closed_only" else 0,\n                  "flat_bars_retained_during_open_session":sum(1 for b,a in pairs if b["open"]==b["high"]==b["low"]==b["close"] or a["open"]==a["high"]==a["low"]==a["close"]),"families":{}}
            for family,timeframes in TIMEFRAMES.items():
                family_item={"timeframes":{},"preliminary_positive_all_fold_rows":0}
                for tf in timeframes:
                    data=lab.resample(pairs,tf)
                    rows=lab.experiment(symbol,data,pip,tf,family)
                    positives=sum(1 for row in rows if row.get("walk_forward_trades",0)>=30 and row.get("walk_forward_expectancy_pips") is not None and row["walk_forward_expectancy_pips"]>0 and all((fold.get("expectancy_pips") or 0)>0 and fold.get("trades",0)>=5 for fold in row.get("folds",[])))
                    family_item["preliminary_positive_all_fold_rows"]+=positives
                    family_item["timeframes"][tf]={
                      "bars_after_resample":len(data),"experiment_rows":len(rows),
                      "preliminary_positive_all_fold_rows":positives,
                      "best_mean_fold_expectancy_pips":max((r["walk_forward_expectancy_pips"] for r in rows if r.get("walk_forward_expectancy_pips") is not None),default=None),
                      "all_results":rows}
                item["families"][family]=family_item
            pair_report["treatments"][treatment]=item
        report["symbols"][symbol]=pair_report
    payload=json.dumps(report,ensure_ascii=False,indent=2,sort_keys=True)
    report["sha256"]=hashlib.sha256(payload.encode()).hexdigest()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"status":"COMPLETED_SENSITIVITY_ONLY","symbols":list(report["symbols"]),
      "file":str(OUT),"sha256":report["sha256"]},indent=2))

if __name__=="__main__":
    run()
