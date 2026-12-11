#!/usr/bin/env python3
"""Train isolated ELIA QUANT research models from committed Dukascopy history.

Artifacts are experimental and never wired into live signal decisions by this job.
"""
from __future__ import annotations
import csv, json, os, sys, hashlib
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
from app.quant_lab.predictive_models import (
    build_supervised_dataset, train_cnn_bilstm_chronological,
    train_xgboost_chronological, evaluate_walk_forward,
    _tabularize, _fit_standardizer,
)

OUT=Path(os.environ.get("ELIA_QUANT_ARTIFACT_DIR","quant-training-output"))
OUT.mkdir(parents=True,exist_ok=True)  # training artifacts stay outside production code
FILES={
 "EURUSD":{
  "M15":["history/eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv"],
  "H1":["history/eurusd-h1-bid-2026-09-01-2026-12-04T07-18.csv"],
  "D1":["history/eurusd-d1-bid-2025-09-01-2026-09-01.csv","history/eurusd-d1-bid-2026-09-01-2026-12-03T21-08.csv"]},
 "GBPUSD":{
  "M15":["history/gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv"],
  "H1":["history/gbpusd-h1-bid-2026-09-01-2026-12-04T07-18.csv"],
  "D1":["history/gbpusd-d1-bid-2025-09-01-2026-09-01.csv","history/gbpusd-d1-bid-2026-09-01-2026-12-03T21-08.csv"]},
}
CYCLE_TF={"SCALP":"M15","SWING":"H1","MULTI_DAY":"D1"}
CYCLE_HORIZON={"SCALP":3,"SWING":8,"MULTI_DAY":5}
STRIDE={"SCALP":5,"SWING":1,"MULTI_DAY":1}


def load_bars(symbol, tf):
    rows={}
    for rel in FILES[symbol][tf]:
        path=ROOT/rel
        with path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    ts=int(row.get("timestamp") or row.get("ts"))
                    bar={k:float(row[k]) for k in ("open","high","low","close")}
                    bar["volume"]=float(row.get("volume") or 0)
                    if any(bar[k]<=0 for k in ("open","high","low","close")):
                        continue
                    if bar["high"]<max(bar["open"],bar["close"],bar["low"]): continue
                    if bar["low"]>min(bar["open"],bar["close"],bar["high"]): continue
                    bar["ts"]=ts
                    rows[ts]=bar
                except (KeyError,TypeError,ValueError,OverflowError):
                    continue
    return [rows[k] for k in sorted(rows)]


class XGBPredictor:
    def __init__(self, model, means, scales):
        self.model=model; self.means=means; self.scales=scales
    def predict(self, X):
        rows=_tabularize(X)
        scaled=[[(row[j]-self.means[j])/self.scales[j] for j in range(len(self.means))] for row in rows]
        return self.model.predict(scaled)


def xgb_fold_trainer(Xtr,ytr,Xv,yv):
    from xgboost import XGBClassifier
    tr=_tabularize(Xtr); va=_tabularize(Xv)
    trs,vas,scaler=_fit_standardizer(tr,va)
    model=XGBClassifier(n_estimators=140,max_depth=3,learning_rate=.03,
        subsample=.8,colsample_bytree=.8,objective="multi:softprob",
        num_class=3,eval_metric="mlogloss",random_state=17,n_jobs=2)
    counts={k:sum(1 for label in ytr if int(label)==k) for k in (0,1,2)}
    weights={k:(len(ytr)/(3*max(1,counts[k]))) for k in (0,1,2)}
    sample_weight=[min(weights[int(label)],6.0) for label in ytr]
    model.fit(trs,ytr,sample_weight=sample_weight,eval_set=[(vas,yv)],verbose=False)
    return XGBPredictor(model,scaler["mean"],scaler["scale"])


def main():
    report={"service":"ELIA_QUANT","model_version":"elia-quant-research-models-v1.3.7",
            "trained_at_utc":datetime.now(timezone.utc).isoformat(),
            "mode":"OFFLINE_RESEARCH_ONLY",
            "training_policy_version":"horizon-purged-wf-v2",
            "model_acceptance_policy":"RESEARCH_ONLY: horizon-purged walk-forward >= 5 folds, accuracy > majority baseline by 2pp, balanced_accuracy >= 0.38, directional recalls >= 0.08, multiclass Brier <= 0.90; not trade validation",
            "trade_validation":"NOT_PERFORMED: committed history is BID OHLC only; ASK, spread, slippage and commission are unavailable",
            "data_coverage":{"requested_symbols":["EURUSD","GBPUSD","USDJPY"],
                             "available_symbols":list(FILES),
                             "missing_symbols":[symbol for symbol in ("EURUSD","GBPUSD","USDJPY") if symbol not in FILES]},
            "data_basis":"committed Dukascopy BID OHLC; no ASK/spread/slippage history",
            "macro_policy":"DXY, yields and news neutralized in historical training until timestamp-aligned history exists",
            "results":[]}
    for symbol in FILES:
        for cycle,tf in CYCLE_TF.items():
            bars=load_bars(symbol,tf)
            snapshot={"bars":{symbol:{tf:bars}}}
            dataset=build_supervised_dataset(snapshot,symbol,cycle,
                sequence_length=24,sample_stride=STRIDE[cycle])
            item={"symbol":symbol,"cycle":cycle,"timeframe":tf,
                  "bars":len(bars),"samples":dataset.get("samples",0),
                  "dataset_state":dataset.get("state")}
            if dataset.get("samples",0)<100:
                item["status"]="SKIPPED_INSUFFICIENT_HISTORY"
                report["results"].append(item); continue
            X,y=dataset["X"],dataset["y"]
            item["class_counts"]={str(k):y.count(k) for k in (0,1,2)}
            # Scale fold sizes with sample count to cap repeated fitting cost.
            wf_window=max(40,len(X)//20)
            wf_step=max(40,len(X)//12)
            # Purge the full future-label horizon at every chronological boundary.
            # Gap is expressed in dataset samples, accounting for the sampling stride.
            purge_gap=max(1,(CYCLE_HORIZON[cycle]+STRIDE[cycle]-1)//STRIDE[cycle])
            item["purge_gap_samples"]=purge_gap
            item["purge_gap_raw_bars"]=CYCLE_HORIZON[cycle]
            wf=evaluate_walk_forward(X,y,xgb_fold_trainer,
                min_train=160,validation_size=wf_window,test_size=wf_window,
                step=wf_step,purge_gap=purge_gap)
            item["xgboost_walk_forward"]=wf
            majority_baseline=max(item["class_counts"].values())/max(1,len(y))
            item["majority_class_baseline"]=round(majority_baseline,4)
            xgb=train_xgboost_chronological(X,y,purge_gap=purge_gap)
            if xgb.get("trained"):
                name=f"{symbol.lower()}_{cycle.lower()}_xgb.json"
                xgb["model"].get_booster().save_model(str(OUT/name))
                item["xgboost"]={k:v for k,v in xgb.items() if k not in ("model","scaler")}
                item["xgboost"]["artifact"]=name
                item["xgboost"]["scaler"]=xgb.get("scaler")
                met=xgb.get("metrics") or {}
                classes=met.get("per_class") or {}
                eligible=(met.get("balanced_accuracy",0)>=0.38 and
                          classes.get("0",{}).get("recall",0)>=0.08 and
                          classes.get("2",{}).get("recall",0)>=0.08 and
                          (wf.get("state")=="WALK_FORWARD_COMPLETE") and
                          wf.get("folds",0)>=5 and
                          wf.get("mean_accuracy",0)>wf.get("mean_majority_baseline",1.0)+0.02 and
                          (met.get("multiclass_brier") is not None) and
                          met.get("multiclass_brier",2.0)<=0.90)
                item["xgboost"]["inference_eligible"]=bool(eligible)
                item["xgboost"]["eligibility_reasons"]=[
                    reason for condition,reason in (
                        (wf.get("state")!="WALK_FORWARD_COMPLETE","WALK_FORWARD_NOT_COMPLETE"),
                        (wf.get("folds",0)<5,"TOO_FEW_WALK_FORWARD_FOLDS"),
                        (wf.get("mean_accuracy",0)<=wf.get("mean_majority_baseline",1.0)+0.02,"WALK_FORWARD_NOT_ABOVE_FOLD_MAJORITY_BASELINE"),
                        (met.get("multiclass_brier") is None or met.get("multiclass_brier",2.0)>0.90,"MULTICLASS_BRIER_HIGH"),
                        (met.get("balanced_accuracy",0)<0.38,"BALANCED_ACCURACY_LOW"),
                        (classes.get("0",{}).get("recall",0)<0.08,"DOWN_RECALL_LOW"),
                        (classes.get("2",{}).get("recall",0)<0.08,"UP_RECALL_LOW"))
                    if condition]
            else: item["xgboost"]=xgb
            cnn=train_cnn_bilstm_chronological(X,y,epochs=30,patience=6,
                                                    purge_gap=purge_gap)
            if cnn.get("trained"):
                name=f"{symbol.lower()}_{cycle.lower()}_cnn_bilstm.pt"
                import torch
                torch.save({"state_dict":cnn["model"].state_dict(),
                    "feature_count":12,"sequence_length":24,
                    "class_map":{"DOWN":0,"FLAT":1,"UP":2},
                    "feature_mean":cnn["feature_mean"],
                    "feature_scale":cnn["feature_scale"],
                    "cycle":cycle,"symbol":symbol},OUT/name)
                item["cnn_bilstm"]={k:v for k,v in cnn.items() if k!="model"}
                item["cnn_bilstm"]["artifact"]=name
                met=cnn.get("metrics") or {}
                classes=met.get("per_class") or {}
                # CNN has no independent walk-forward report in this pipeline.
                # Do not silently borrow XGBoost's walk-forward score for CNN approval.
                eligible=False
                item["cnn_bilstm"]["inference_eligible"]=False
                item["cnn_bilstm"]["eligibility_reasons"]=["CNN_WALK_FORWARD_NOT_MEASURED"]
            else: item["cnn_bilstm"]=cnn
            item["status"]="RESEARCH_INFERENCE_ELIGIBLE_NOT_TRADE_VALIDATED" if (
                item["xgboost"].get("inference_eligible") or item["cnn_bilstm"].get("inference_eligible")) else "NO_MODEL_PASSED_RESEARCH_GATE"
            report["results"].append(item)
            (OUT/"training_report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False))
    (OUT/"training_report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False))
    # Emit a checksum manifest for every trained model. The report itself is
    # deliberately excluded because it contains the manifest-referenced names.
    files={}
    for path in sorted(OUT.iterdir()):
        if path.is_file() and path.name not in {"artifact_manifest.json","training_report.json"}:
            digest=hashlib.sha256(path.read_bytes()).hexdigest()
            files[path.name]=digest
    manifest={"schema_version":1,"model_version":report["model_version"],
              "generated_at_utc":datetime.now(timezone.utc).isoformat(),
              "files":files,"execution_enabled":False}
    (OUT/"artifact_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False))
    print(json.dumps({"training_report":report,"artifact_manifest":manifest},indent=2,ensure_ascii=False))


if __name__=="__main__":
    main()
