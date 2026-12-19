#!/usr/bin/env python3
"""Fold-level HAC inference, moving-block confidence intervals, and Holm correction."""
from __future__ import annotations
import hashlib, json, math, random, statistics
from collections import defaultdict
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"research-artifacts"/"indicator_sweep_report.json"
OUT=ROOT/"research-artifacts"/"statistical_validation_report.json"
MIN_TRADES=20
BOOTSTRAP_REPS=400
ALPHA=0.05

def hac_one_sided_p(values):
    n=len(values)
    if n<MIN_TRADES:
        return 1.0, None, None
    mean=statistics.mean(values)
    centered=[x-mean for x in values]
    lag=min(5,max(1,int(n**(1/3))))
    gamma=[]
    for k in range(lag+1):
        gamma.append(sum(centered[i]*centered[i-k] for i in range(k,n))/n)
    long_run=gamma[0]+2*sum((1-k/(lag+1))*gamma[k] for k in range(1,lag+1))
    # A non-positive HAC long-run variance is not evidence of zero uncertainty.
    # Fail closed rather than converting a degenerate estimate into p=0.
    if not math.isfinite(long_run) or long_run<=0:
        return 1.0, mean, None
    variance=long_run/n
    se=math.sqrt(variance)
    z=mean/se
    p=0.5*math.erfc(z/math.sqrt(2))
    return min(1.0,max(0.0,p)),mean,se

def block_bootstrap_ci(values, seed):
    n=len(values)
    if n<MIN_TRADES:
        return None
    block=max(2,int(round(n**(1/3))))
    rng=random.Random(seed)
    means=[]
    for _ in range(BOOTSTRAP_REPS):
        sample=[]
        while len(sample)<n:
            start=rng.randrange(n)
            sample.extend(values[(start+j)%n] for j in range(block))
        means.append(statistics.mean(sample[:n]))
    means.sort()
    return [means[int(.025*(len(means)-1))],means[int(.975*(len(means)-1))]]

def holm_adjust(items):
    ordered=sorted(items,key=lambda x:x["p_value"])
    m=len(ordered);running=0.0
    for rank,item in enumerate(ordered):
        adjusted=min(1.0,(m-rank)*item["p_value"])
        running=max(running,adjusted)
        item["holm_adjusted_p"]=running
    return items

def run():
    report=json.loads(SOURCE.read_text(encoding="utf-8"))
    rows=report.get("strategies",[])
    results=[]
    by_family=defaultdict(list)
    for row in rows:
        cost=row.get("cost")
        key=(row.get("symbol"),row.get("family"),row.get("timeframe"),row.get("strategy"),row.get("param_id"))
        fold_results=[]
        for fi,fold in enumerate(row.get("folds",[])):
            values=fold.get("trade_net_pips")
            if not isinstance(values,list) or any(not isinstance(x,(int,float)) or not math.isfinite(x) for x in values):
                values=[]
            values=[float(x) for x in values]
            p,mean,se=hac_one_sided_p(values)
            seed=int(hashlib.sha256(f"{key}|{cost}|{fi}".encode()).hexdigest()[:8],16)
            ci=block_bootstrap_ci(values,seed)
            item={"key":key,"cost":cost,"fold":fi+1,"trades":len(values),
                  "mean_expectancy_pips":mean,"hac_se_pips":se,"p_value":p,
                  "block_bootstrap_95ci_pips":ci,
                  "inference_eligible":len(values)>=MIN_TRADES}
            fold_results.append(item)
            by_family[(cost,fi)].append(item)
        results.append({"symbol":key[0],"family":key[1],"timeframe":key[2],"strategy":key[3],"param_id":key[4],
                        "cost":cost,"folds":fold_results})
    for group in by_family.values():
        holm_adjust(group)
    # A row passes only if every one of its three folds has enough trades,
    # positive mean, positive block-bootstrap lower bound, and Holm-adjusted p < alpha.
    for row in results:
        row["statistical_screen_pass"]=(
            len(row["folds"])==3 and all(
                f["inference_eligible"] and f["mean_expectancy_pips"] is not None and
                f["mean_expectancy_pips"]>0 and f["block_bootstrap_95ci_pips"] is not None and
                f["block_bootstrap_95ci_pips"][0]>0 and f.get("holm_adjusted_p",1)>0 and
                f["holm_adjusted_p"]<ALPHA for f in row["folds"]))
    grouped=defaultdict(dict)
    for row in results:
        key=(row["symbol"],row["family"],row["timeframe"],row["strategy"],row["param_id"])
        grouped[key][row["cost"]]=row["statistical_screen_pass"]
    robust=[{"symbol":k[0],"family":k[1],"timeframe":k[2],"strategy":k[3],"param_id":k[4]}
            for k,costs in grouped.items()
            if len(costs)==3 and all(costs.values())]
    summary={
      "input_rows":len(rows),"statistical_rows":len(results),
      "cost_fold_holm_families":len(by_family),
      "minimum_trades_per_fold_for_inference":MIN_TRADES,
      "moving_block_bootstrap_replicates":BOOTSTRAP_REPS,
      "holm_alpha":ALPHA,
      "single_cost_fold_statistical_passes":sum(x["statistical_screen_pass"] for x in results),
      "cross_cost_statistical_robust_candidates":len(robust),
      "research_only":True,"execution_enabled":False,"holdout_used":False}
    payload={"research_only":True,"execution_enabled":False,"holdout_used":False,
      "methodology":"Fold-specific Newey-West/HAC one-sided normal approximation; circular moving-block percentile CI; Holm correction within each cost-scenario × chronological-fold family. Insufficient samples fail closed.",
      "limitations":["Normal approximation is asymptotic; small samples are marked ineligible.",
       "Moving-block bootstrap is a sensitivity interval, not a proof of stationarity.",
       "Holm families are corrected separately per cost scenario and fold.",
       "This is not a final untouched holdout and cannot authorize deployment."],
      "summary":summary,"robust_candidates":robust,"results":results}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,indent=2))

if __name__=="__main__":
    run()
