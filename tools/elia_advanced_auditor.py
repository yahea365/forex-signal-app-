#!/usr/bin/env python3
"""Stage-2 read-only ELIA QUANT audit: FX-MoE, forecast models and scalp gates."""
from __future__ import annotations
import json, math, sys, time
from bisect import bisect_right
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from types import SimpleNamespace
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "signal_auditor" / "engine_modules"))
sys.path.insert(0, str(ROOT / "tools"))
from elia_signal_auditor import (
    FILES, HISTORY, M15_MS, PIP, aggregate, load_pair, metrics,
    resolve_trade, weekend_gap,
)
from quant_lab.fx_moe_signals import enrich_fx_moe
import elia_predictive_ai_v1 as predictive
import probabilistic_forecast_v1 as probabilistic
from quant_lab.scalping import ScalpConfig, ScalpContext, ScalpDecisionEngine

class MoeBar:
    def __init__(self, ts, bar):
        self.time = str(ts)
        self.open, self.high, self.low, self.close = bar.open, bar.high, bar.low, bar.close
        self.volume = None

def frame_from_bars(items):
    return [MoeBar(ts, bar) for ts, bar in items]

def to_frame(items):
    rows = []
    for ts, bar in items:
        rows.append((pd.to_datetime(ts, unit="ms", utc=True), bar.open, bar.high, bar.low, bar.close, 0.0))
    if not rows:
        return pd.DataFrame(columns=["open","high","low","close","volume"])
    return pd.DataFrame(rows, columns=["time","open","high","low","close","volume"]).set_index("time")

def summarize_probabilities(records):
    if not records:
        return {"samples": 0, "status": "NO_SAMPLES"}
    actual = [r["actual"] for r in records]
    probs = [r["probabilities"] for r in records]
    pred = [max(range(3), key=lambda k: p[k]) for p in probs]
    n = len(records)
    brier = sum(sum((p[k] - (1.0 if y == k else 0.0))**2 for k in range(3))/3
                for p, y in zip(probs, actual)) / n
    logloss = -sum(math.log(max(1e-12, p[y])) for p, y in zip(probs, actual)) / n
    counts = [actual.count(k) for k in range(3)]
    recalls = [sum(1 for y, z in zip(actual, pred) if y == k and z == k) / counts[k]
               for k in range(3) if counts[k]]
    selected = [r for r in records if r.get("emitted")]
    selected_correct = sum(1 for r in selected if r["predicted"] == r["actual"])
    return {
        "samples": n, "class_counts_DOWN_FLAT_UP": counts,
        "accuracy_pct": round(100*sum(a == b for a,b in zip(actual,pred))/n, 2),
        "balanced_accuracy_pct": round(100*mean(recalls), 2) if recalls else None,
        "multiclass_brier": round(brier, 6), "log_loss": round(logloss, 6),
        "emitted_predictions": len(selected),
        "emission_coverage_pct": round(100*len(selected)/n, 2),
        "emitted_direction_accuracy_pct": round(100*selected_correct/len(selected), 2) if selected else None,
        "status": "LOW_SAMPLE_NOT_CALIBRATED" if n < 100 else "REQUIRES_CALIBRATION_REVIEW",
    }

def qmoe_replay(symbol, rows):
    h1, h4, d1 = aggregate(rows, 60), aggregate(rows, 240), aggregate(rows, 1440)
    h1_ends, h4_ends, d1_ends = [x[0] for x in h1], [x[0] for x in h4], [x[0] for x in d1]
    n = len(rows)
    fold_start, fold_width = int(n*.40), (n-int(n*.40))//6
    trades = {"SWING": [], "MULTI_DAY": []}
    fold_report, expert_coverage = {}, Counter()
    for fold in range(6):
        start = fold_start + fold*fold_width
        end = n if fold == 5 else fold_start + (fold+1)*fold_width
        next_free = {"SWING": start, "MULTI_DAY": start}
        fold_trades = {"SWING": [], "MULTI_DAY": []}
        # MoE is evaluated at each completed H4 boundary. All inputs end at the decision close.
        for i in range(max(start, 35*96), min(end-1, n-1), 16):
            close_ts = rows[i]["ts"] + M15_MS
            if close_ts % (4*60*60*1000) != 0:
                continue
            n1, n4, nd = bisect_right(h1_ends, close_ts), bisect_right(h4_ends, close_ts), bisect_right(d1_ends, close_ts)
            h1_bars = frame_from_bars(h1[max(0,n1-300):n1])
            h4_bars = frame_from_bars(h4[max(0,n4-300):n4])
            d1_bars = frame_from_bars(d1[max(0,nd-300):nd])
            market = SimpleNamespace(
                symbol=symbol, bid=rows[i]["bid"]["close"], ask=rows[i]["ask"]["close"],
                h1=h1_bars, h4=h4_bars, d1=d1_bars,
                dxy_bias=None, data_age_seconds=0.0,
            )
            result = {"signals": []}
            snapshot = {"now_ms": close_ts, "dxy": {}}
            diag = enrich_fx_moe(market, result, snapshot, news_context={})
            for name, expert in (diag.get("experts") or {}).items():
                if name in ("trend","mean_reversion"):
                    for tf, item in expert.items():
                        if item.get("available"): expert_coverage[f"{name}_{tf}"] += 1
                elif expert.get("available"):
                    expert_coverage[name] += 1
            entry_i = i+1
            for signal in result.get("signals", []):
                cycle = str(signal.get("engine") or signal.get("cycle") or "").upper()
                if cycle not in trades or entry_i < next_free[cycle]:
                    continue
                max_bars = max(1, int(math.ceil(float(signal.get("expires_minutes",0))/15)))
                if entry_i + max_bars >= end:
                    continue
                sim = SimpleNamespace(
                    direction=signal["direction"], entry=signal["entry"],
                    stop_loss=signal["stop_loss"], take_profits=signal["take_profits"],
                    expires_minutes=signal["expires_minutes"], engine=cycle,
                )
                trade = resolve_trade(symbol, sim, rows, entry_i, end)
                if trade:
                    trade["engine"] = cycle
                    trades[cycle].append(trade)
                    fold_trades[cycle].append(trade)
                    next_free[cycle] = trade["exit_index"]+1
        fold_report[f"WF_{fold+1}"] = {
            name: {"trades": len(fold_trades[name]), "metrics_0_5_extra_pips": metrics(fold_trades[name],.5)}
            for name in trades
        }
    engine_report = {}
    for name, items in trades.items():
        holdout = [t for t in items if t["entry_ts"] >= rows[int(n*.8)]["ts"]]
        all_m = metrics(items,.5); hold_m = metrics(holdout,.5)
        if all_m["trades"] < 30 or hold_m["trades"] < 30:
            verdict = "LOW_SAMPLE_NOT_VALIDATED"
        elif all_m["expectancy_pips"] <= 0 or not all_m["profit_factor"] or all_m["profit_factor"] <= 1:
            verdict = "NOT_PASSED"
        elif hold_m["expectancy_pips"] <= 0 or not hold_m["profit_factor"] or hold_m["profit_factor"] <= 1:
            verdict = "NOT_PASSED"
        else:
            verdict = "PROVISIONAL_REVIEW"
        engine_report[name] = {
            "all_six_folds_at_0_5_extra_pips": all_m,
            "final_20pct_holdout_at_0_5_extra_pips": hold_m,
            "verdict": verdict,
        }
    return {
        "aggregated_bars": {"H1":len(h1),"H4":len(h4),"D1":len(d1)},
        "folds": fold_report, "engines": engine_report,
        "expert_availability_observations": dict(expert_coverage),
        "data_gaps": {
            "volume": "UNAVAILABLE: source CSV has no real/tick volume; volume expert is omitted",
            "DXY": "UNAVAILABLE: no timestamp-aligned historical DXY BID/ASK series",
            "news": "UNAVAILABLE: no historical event surprise and measured reaction series",
        },
    }

def contiguous_rows(symbol, rows):
    # Reuse the production predictive AI parser's exact timestamp/gap policy.
    raw = {"bars": {symbol: {"M15": [
        {"ts": r["ts"], **r["bid"]} for r in rows
    ]}}}
    parsed, stamps = predictive._rows(raw, symbol)
    return parsed, stamps

def forecast_replay(symbol, rows):
    parsed, stamps = contiguous_rows(symbol, rows)
    # The forecast engine can calculate with 160 bars; the predictive AI needs
    # 520 past bars. Score only horizons with real future bars in the same
    # uninterrupted segment; never bridge an intraday/weekend data gap.
    weekend_hours = []
    for left, right in zip(rows, rows[1:]):
        gap = right["ts"] - left["ts"]
        old_dt = datetime.fromtimestamp(left["ts"]/1000,timezone.utc)
        new_dt = datetime.fromtimestamp(right["ts"]/1000,timezone.utc)
        if old_dt.weekday() == 4 and new_dt.weekday() == 6 and gap > M15_MS:
            weekend_hours.append(round(gap/3_600_000,2))
    parser_gap = {
        "engine_weekend_gap_acceptance_hours":[36,72],
        "observed_source_weekend_gap_hours":sorted(set(weekend_hours)),
        "latest_contiguous_bars_under_engine_parser":len(parsed),
        "status":"WEEKEND_GAP_POLICY_MISMATCH" if any(x < 36 for x in weekend_hours) else "NO_MISMATCH_DETECTED",
        "note":"Production AI parser accepts Friday-to-Sunday gaps only from 36 to 72 hours; the supplied BID/ASK history has shorter weekend closures, so the parser starts a new history segment."
    }
    if len(parsed) < 160 + 24 + 1:
        return {"probabilistic": {}, "predictive_ai": {},
                "parser_gap_diagnostic":parser_gap,
                "status":"INSUFFICIENT_CONTIGUOUS_HISTORY"}
    def spaced(first,last,count=16):
        if last < first:
            return []
        if count == 1 or last == first:
            return [first]
        return sorted(set(round(first+k*(last-first)/(count-1)) for k in range(count)))
    stat_origins = spaced(160,len(parsed)-97,16)
    stat_records = {h: [] for h in probabilistic.HORIZONS}
    for i in stat_origins:
        start=max(0,i-1199)
        window=parsed[start:i+1]
        stamp=stamps[i]
        snapshot={"bars":{symbol:{"M15":[
            {"ts":stamps[j],"open":parsed[j][0],"high":parsed[j][1],
             "low":parsed[j][2],"close":parsed[j][3]}
            for j in range(start,i+1)
        ]}}}
        original_time=time.time
        try:
            time.time=lambda:(stamp+60_000)/1000.0
            forecast=probabilistic.forecast_symbol(snapshot,symbol)
        finally:
            time.time=original_time
        if forecast.get("state")!="FORECAST_AVAILABLE":
            continue
        close=parsed[i][3]
        rs=probabilistic._returns([x[3] for x in window])
        vol=probabilistic._ewma_vol(rs)
        for horizon,steps in probabilistic.HORIZONS.items():
            if i+steps>=len(parsed):
                continue
            h=forecast["horizons"][horizon]
            move=math.log(parsed[i+steps][3]/close)
            flat_band=max(vol*math.sqrt(steps)*.10,1e-8)
            actual=2 if move>flat_band else (0 if move < -flat_band else 1)
            p=[h["model_probability_down_pct"]/100,
               h["model_probability_flat_pct"]/100,
               h["model_probability_up_pct"]/100]
            stat_records[horizon].append({"actual":actual,"probabilities":p})
    ai_horizons={"30m":2,"4h":16,"24h":96}
    ai_records={h:[] for h in ai_horizons}
    ai_origins=spaced(520,len(parsed)-17,16) if len(parsed)>=537 else []
    for i in ai_origins:
        ai_window=parsed[max(0,i-899):i+1]
        for horizon,steps in ai_horizons.items():
            if i+steps>=len(parsed):
                continue
            fitted=predictive._direction_model(ai_window,steps)
            if not fitted:
                continue
            model,val_acc,baseline,train_n=fitted
            p=predictive._predict(model,predictive._features(ai_window,len(ai_window)-1))
            actual=predictive._label(parsed,i,steps)
            order=sorted(range(3),key=lambda k:p[k],reverse=True)
            emitted=max(p)>=.48 and val_acc>=baseline+.015
            ai_records[horizon].append({
                "actual":actual,"probabilities":p,"predicted":order[0],
                "emitted":emitted,"validation_accuracy":val_acc,
                "validation_baseline":baseline,"training_samples":train_n,
            })
    return {
        "contiguous_bars":len(parsed),
        "statistical_origin_count":len(stat_origins),
        "predictive_ai_origin_count":len(ai_origins),
        "probabilistic":{h:summarize_probabilities(v) for h,v in stat_records.items()},
        "predictive_ai":{h:summarize_probabilities(v) for h,v in ai_records.items()},
        "parser_gap_diagnostic":parser_gap,
        "notes":[
            "Each forecast origin sees only candles available at that origin; target candles are used only for scoring.",
            "Only uninterrupted price segments are used; no missing candle is forward-filled or synthesized.",
            "The supplied BID/ASK history's weekend gap is shorter than the predictive AI parser's 36-hour minimum; this materially truncates the continuous history.",
            "Predictive AI is scored at 30m and 4h where future bars exist; 24h is left unscored when the segment has insufficient future bars.",
            "All forecast metrics are preliminary, low-sample diagnostics, not calibration certification.",
        ],
    }

def scalp_gate_audit(symbol, rows):
    h1 = aggregate(rows,60)
    engine = ScalpDecisionEngine(ScalpConfig())
    reasons = Counter()
    checked = 0
    start = max(int(len(rows)*.8), 35*96+300)
    # Daily samples are sufficient to characterize gate availability without
    # pretending an unavailable, unverified model artifact exists.
    for i in range(start, len(rows)-1, 96):
        close_ts = rows[i]["ts"]+M15_MS
        n1 = bisect_right([x[0] for x in h1],close_ts)
        m15_slice = rows[max(0,i-299):i+1]
        h1_slice = h1[max(0,n1-150):n1]
        m15_df = pd.DataFrame(
            [{"open":x["bid"]["open"],"high":x["bid"]["high"],"low":x["bid"]["low"],
              "close":x["bid"]["close"],"volume":0.0,
              "time":pd.to_datetime(x["ts"],unit="ms",utc=True)} for x in m15_slice]
        ).set_index("time")
        h1_df = to_frame(h1_slice)
        now = datetime.fromtimestamp(close_ts/1000,timezone.utc)
        ctx = ScalpContext(symbol,now,m15_df,h1_df,
            rows[i]["bid"]["close"],rows[i]["ask"]["close"],[],None,None)
        decision = engine.decide(ctx)
        code = decision.reason_codes[0] if decision.reason_codes else decision.action
        reasons[code] += 1
        checked += 1
    return {
        "sampled_decisions":checked,"reason_counts":dict(reasons),
        "validated_model_artifact_available":False,
        "trade_performance_verdict":"NOT_EVALUABLE",
        "explanation":"The live scalp gate requires a checksum-verified chronological OOS model artifact. No such artifact is committed with this audit input; the auditor deliberately does not substitute uncalibrated forecast probabilities.",
        "historical_news_gate":"NOT_EVALUABLE: historical event calendar/reaction feed is not bundled.",
    }

def main():
    outdir = Path("reports"); outdir.mkdir(parents=True,exist_ok=True)
    report = {
        "generated_at_utc":datetime.now(timezone.utc).isoformat(),
        "scope":"read-only; no production, Railway, database or broker changes",
        "engine_source_ref":"elia-quant-1.3.2-full-motors-reversal",
        "engine_source_commit":"fcef4455d9032816a221fc28424ff7877c30342a",
        "module_source_blobs":{
            "fx_moe_signals.py":"c3747c219f95354e8b4489ecb845fa2a2019e196",
            "scalping.py":"7bb3cc68d79cfacec8ae44c5e35b4a01b0861dce",
            "elia_predictive_ai_v1.py":"df10f1162981e6c1b85051b698eec438ad89a852",
            "probabilistic_forecast_v1.py":"b2a36ef2f0c45f4ad5c14191d3551d7691eda39e",
        },
        "pairs":{},
    }
    for symbol in ("EURUSD","GBPUSD"):
        rows, data_info = load_pair(symbol)
        report["pairs"][symbol] = {
            "matched_m15_bid_ask_bars":len(rows),
            "range_utc":[data_info["first_utc"],data_info["last_utc"]],
            "q_moe":qmoe_replay(symbol,rows),
            "forecast_models":forecast_replay(symbol,rows),
            "scalp_gate_readiness":scalp_gate_audit(symbol,rows),
        }
    (outdir/"elia_advanced_audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    lines=[
        "# ELIA QUANT — Stage 2 advanced audit","",
        f"Generated: {report['generated_at_utc']}","",
        "**Scope:** read-only historical replay; no live deployment or broker actions.",
        "","## Q-MOE technical replay","",
        "| Pair | Cycle | Trades | Net pips | Expectancy | PF | Holdout trades | Verdict |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for symbol,data in report["pairs"].items():
        for cycle,result in data["q_moe"]["engines"].items():
            m=result["all_six_folds_at_0_5_extra_pips"]; h=result["final_20pct_holdout_at_0_5_extra_pips"]
            lines.append(f"| {symbol} | {cycle} | {m['trades']} | {m['net_pips']} | {m['expectancy_pips']} | {m['profit_factor']} | {h['trades']} | {result['verdict']} |")
    lines += ["","## Forecast model diagnostics","","| Pair | Model / horizon | Samples | Accuracy | Balanced accuracy | Brier | Coverage | Status |",
              "|---|---|---:|---:|---:|---:|---:|---|"]
    for symbol,data in report["pairs"].items():
        fm=data["forecast_models"]
        for h,m in fm["probabilistic"].items():
            lines.append(f"| {symbol} | Statistical {h} | {m.get('samples',0)} | {m.get('accuracy_pct')} | {m.get('balanced_accuracy_pct')} | {m.get('multiclass_brier')} | — | {m.get('status')} |")
        for h,m in fm["predictive_ai"].items():
            lines.append(f"| {symbol} | Predictive AI {h} | {m.get('samples',0)} | {m.get('accuracy_pct')} | {m.get('balanced_accuracy_pct')} | {m.get('multiclass_brier')} | {m.get('emission_coverage_pct')}% | {m.get('status')} |")
    lines += ["","## Scalp readiness (not trade performance)","","| Pair | Samples | Top blocker / status |",
              "|---|---:|---|"]
    for symbol,data in report["pairs"].items():
        s=data["scalp_gate_readiness"]
        top=sorted(s["reason_counts"].items(),key=lambda x:x[1],reverse=True)[:3]
        lines.append(f"| {symbol} | {s['sampled_decisions']} | {', '.join(f'{k}={v}' for k,v in top)} |")
    lines += [
        "","## Evidence limitations","",
        "- Q-MOE is replayed with real BID/ASK price history and its production scoring/risk functions. The committed data has no historical volume, DXY, or event-surprise/reaction stream; those experts are explicitly unavailable, not fabricated.",
        "- Q-MOE weights are transparent regime priors, not trained outcome weights.",
        "- Scalp trade performance is NOT EVALUABLE until a checksum-verified chronological OOS model artifact and historical news inputs are available. Gate counts only diagnose structural readiness.",
        "- Forecast samples are deliberately small (16 spaced origins per pair) and are preliminary diagnostics, not calibration certification.",
        "- Statistical forecast probabilities use the model's volatility-scaled outcome threshold. Predictive AI is evaluated at 30m/4h when future bars exist; its reversal-risk heuristic remains uncalibrated.",
        "- The source BID/ASK history has Friday-to-Sunday gaps of 26.25-27.25 hours, while the production predictive-AI parser accepts only 36-72 hours. The latest continuous run is therefore truncated; this is a data-parser compatibility issue to review separately, not silently patched in the audit.",
        "- A low sample, missing expert, or uncalibrated output is never labelled a pass.",
        "- All price tests use executable BID/ASK sides; same-bar stop/target collisions resolve conservatively to stop.",
        "",
    ]
    (outdir/"elia_advanced_audit.md").write_text("\n".join(lines),encoding="utf-8")
    print(json.dumps({"report":"reports/elia_advanced_audit.md","pairs":list(report["pairs"])},ensure_ascii=False))

if __name__=="__main__":
    main()
