"""Optional research model toolkit for four independent FX signal families.

No trained weights are bundled. Training is chronological and explicitly
separate from live inference. PyTorch/XGBoost are optional dependencies.
"""
from __future__ import annotations
from math import isfinite
from typing import Any
import json
from pathlib import Path

CYCLE_CONFIG = {
    "SCALP": {"timeframe": "M15", "lookback": 96, "horizon_bars": 3},
    "SWING": {"timeframe": "H1", "lookback": 120, "horizon_bars": 8},
    "MULTI_DAY": {"timeframe": "D1", "lookback": 90, "horizon_bars": 5},
    "REVERSAL": {"timeframe": "M15", "lookback": 96, "horizon_bars": 16},
}
FEATURE_NAMES = ("return_1", "return_3", "range_pct", "body_pct", "rsi14",
                 "atr14_pct", "ema_gap_12_26", "momentum_10", "volume_change",
                 "dxy_context", "rate_spread_pp", "news_surprise")


def _safe(v: Any, default: float = 0.0) -> float:
    try:
        x=float(v)
        return x if isfinite(x) else default
    except (TypeError,ValueError,OverflowError):
        return default


def _rsi(closes: list[float], period: int=14) -> float:
    if len(closes)<period+1: return 50.0
    diffs=[closes[i]-closes[i-1] for i in range(len(closes)-period,len(closes))]
    gains=sum(max(x,0) for x in diffs)/period
    losses=sum(max(-x,0) for x in diffs)/period
    if losses==0: return 100.0 if gains else 50.0
    return 100.0-100.0/(1.0+gains/losses)


def _ema(values: list[float], period: int) -> float:
    if not values: return 0.0
    alpha=2.0/(period+1)
    result=values[0]
    for x in values[1:]: result=alpha*x+(1-alpha)*result
    return result


def build_cycle_features(snapshot: dict[str,Any], symbol: str, cycle: str) -> dict[str,Any]:
    cfg=CYCLE_CONFIG.get(cycle)
    if not cfg: return {"state":"UNAVAILABLE","reason":"چرخه ناشناخته"}
    rows=(((snapshot.get("bars") or {}).get(symbol) or {}).get(cfg["timeframe"]) or [])
    if not isinstance(rows,list): rows=[]
    clean=[]
    for r in rows:
        if not isinstance(r,dict) or r.get("complete") is False: continue
        try:
            o,h,l,c=(_safe(r[k],float("nan")) for k in ("open","high","low","close"))
            if all(isfinite(x) and x>0 for x in (o,h,l,c)) and h>=max(o,l,c) and l<=min(o,h,c):
                clean.append((o,h,l,c,_safe(r.get("volume"))))
        except (KeyError,TypeError): continue
    clean=clean[-cfg["lookback"]:]
    if len(clean)<30:
        return {"state":"WAIT","cycle":cycle,"timeframe":cfg["timeframe"],
                "usable_bars":len(clean),"required_bars":30}
    closes=[r[3] for r in clean]; last=closes[-1]
    returns=[closes[i]/closes[i-1]-1 for i in range(1,len(closes))]
    ranges=[(r[1]-r[2])/r[3] for r in clean]
    bodies=[(r[3]-r[0])/r[3] for r in clean]
    avg_range=sum(ranges[-14:])/min(14,len(ranges))
    vol=clean[-1][4]/max(sum(r[4] for r in clean[-21:-1])/max(1,len(clean[-21:-1])),1e-12) if clean[-1][4]>0 else 0
    rates=(snapshot.get("rate_differentials") or {})
    rate_ctx={}
    try:
        from .ensemble_overlay import validate_rate_differentials
        now_ms=int(snapshot.get("now_ms") or 0)
        checked=validate_rate_differentials(rates,symbol,now_ms) if now_ms else {}
        if checked.get("state")=="READY": rate_ctx=checked
    except (ImportError,TypeError,ValueError): pass
    dxy_ctx=snapshot.get("dxy") or {}
    dxy_trend=str(dxy_ctx.get("trend","")).upper()
    dxy=1.0 if dxy_trend=="SELL" else -1.0 if dxy_trend=="BUY" else 0.0
    news_rows=((snapshot.get("news") or {}).get("events") or [])
    # Only already-published surprises with an explicit pair bias are exposed.
    surprise=0.0
    for e in news_rows:
        if isinstance(e,dict) and e.get("pair_bias") in ("positive","negative"):
            surprise += _safe(e.get("raw_surprise")) * (1 if e["pair_bias"]=="positive" else -1)
    feat=[returns[-1],sum(returns[-3:]),ranges[-1],bodies[-1],_rsi(closes),
          avg_range,(_ema(closes[-60:],12)-_ema(closes[-60:],26))/last,
          closes[-1]/closes[-min(11,len(closes))]-1,vol,dxy,
          _safe(rate_ctx.get("spread_percentage_points")),surprise]
    if not all(isfinite(x) for x in feat):
        return {"state":"WAIT","cycle":cycle,"reason":"ویژگی غیرمعتبر"}
    return {"state":"FEATURES_READY","cycle":cycle,"timeframe":cfg["timeframe"],
            "horizon_bars":cfg["horizon_bars"],"feature_names":list(FEATURE_NAMES),
            "features":[round(x,10) for x in feat],"latest_close":last,
            "usable_bars":len(clean),"model_status":"NOT_TRAINED",
            "warning":"ویژگی‌سازی آماده است؛ تا آموزش walk-forward و ثبت وزن‌ها پیش‌بینی مدل فعال نیست."}


def build_supervised_dataset(snapshot: dict[str,Any], symbol: str, cycle: str,
                             sequence_length: int=24, sample_stride: int=1) -> dict[str,Any]:
    """Build ordered rolling sequences and future-return labels without lookahead.

    Labels are DOWN/FLAT/UP classes encoded as 0/1/2. Flat threshold is one
    estimated ATR fraction over the cycle horizon. Dataset is research-only.
    """
    cfg=CYCLE_CONFIG.get(cycle)
    if not cfg: return {"state":"UNAVAILABLE","reason":"چرخه ناشناخته"}
    rows=(((snapshot.get("bars") or {}).get(symbol) or {}).get(cfg["timeframe"]) or [])
    if not isinstance(rows,list): return {"state":"WAIT","samples":0}
    clean=[]
    for r in rows:
        try:
            o,h,l,cl=(_safe(r[k],float("nan")) for k in ("open","high","low","close"))
            if all(isfinite(x) and x>0 for x in (o,h,l,cl)) and h>=max(o,l,cl) and l<=min(o,h,cl):
                clean.append(r)
        except (KeyError,TypeError): pass
    X=[]; y=[]; endpoints=[]
    # Do not backfill today's macro/news snapshot into historical samples.
    training_snapshot=dict(snapshot)
    training_snapshot.pop("dxy",None)
    training_snapshot.pop("rate_differentials",None)
    training_snapshot.pop("news",None)
    horizon=cfg["horizon_bars"]
    start=max(30+sequence_length-1,sequence_length)
    stride=max(1,int(sample_stride))
    for end in range(start,len(clean)-horizon,stride):
        # Each feature calculation only needs the most recent lookback window.
        # Passing the full historical prefix here caused quadratic list copying.
        seq=[]
        for j in range(end-sequence_length+1,end+1):
            prefix=dict(training_snapshot)
            prefix_bars=clean[max(0,j-cfg["lookback"]+1):j+1]
            prefix["bars"]={**(training_snapshot.get("bars") or {}),
                            symbol:{**(((training_snapshot.get("bars") or {}).get(symbol) or {})),
                                    cfg["timeframe"]:prefix_bars}}
            f=build_cycle_features(prefix,symbol,cycle)
            if f.get("state")!="FEATURES_READY": break
            seq.append(f["features"])
        if len(seq)!=sequence_length: continue
        entry=_safe(clean[end].get("close")); future=_safe(clean[end+horizon].get("close"))
        if entry<=0 or future<=0: continue
        # Volatility-scaled neutral band estimated only from bars available at entry.
        recent=clean[max(0,end-13):end+1]
        atr=sum((_safe(x.get("high"))-_safe(x.get("low"))) for x in recent)/len(recent)
        threshold=max(0.45*atr/entry,1e-6)
        change=future/entry-1
        label=2 if change>threshold else 0 if change < -threshold else 1
        X.append(seq); y.append(label); endpoints.append(end)
    return {"state":"DATASET_READY" if len(X)>=40 else "INSUFFICIENT_SAMPLES",
            "X":X,"y":y,"endpoints":endpoints,"samples":len(X),
            "feature_count":len(FEATURE_NAMES),"sequence_length":sequence_length,
            "sample_stride":stride,"macro_history_policy":"NEUTRALIZED_UNTIL_TIMESTAMP_ALIGNED_HISTORY",
            "class_map":{"DOWN":0,"FLAT":1,"UP":2},
            "warning":"برچسب‌ها با کندل‌های آینده ساخته می‌شوند؛ تقسیم زمانی باید قبل از آموزش رعایت شود."}



def chronological_split(X: Any, y: Any, train_fraction: float=.70,
                        validation_fraction: float=.15, purge_gap: int=3):
    """Ordered train/validation/test split with a label-overlap purge gap."""
    n=len(X); gap=max(0,int(purge_gap))
    a=int(n*train_fraction); b=int(n*(train_fraction+validation_fraction))
    if n<40 or not (0<a<b<n) or a+gap>=b or b+gap>=n:
        raise ValueError("insufficient chronological samples after purge")
    return (X[:a],y[:a]),(X[a+gap:b],y[a+gap:b]),(X[b+gap:],y[b+gap:])


def walk_forward_indices(n: int, min_train: int=160, validation_size: int=40,
                         test_size: int=40, step: int=40, purge_gap: int=3):
    """Expanding-window walk-forward folds; each boundary purges overlapping labels."""
    folds=[]; train_end=min_train
    while train_end+2*purge_gap+validation_size+test_size<=n:
        val_start=train_end+purge_gap
        val_end=val_start+validation_size
        test_start=val_end+purge_gap
        test_end=test_start+test_size
        folds.append({"train":(0,train_end),"validation":(val_start,val_end),
                      "test":(test_start,test_end)})
        train_end+=max(1,step)
    return folds


def _tabularize(X: Any):
    """Summarize sequences as last, mean and std features for tree models."""
    rows=[]
    for sample in X:
        if len(sample)>0 and isinstance(sample[0],(list,tuple)):
            width=len(sample[0]); n=len(sample)
            means=[sum(float(row[j]) for row in sample)/n for j in range(width)]
            stds=[]
            for j in range(width):
                var=sum((float(row[j])-means[j])**2 for row in sample)/n
                stds.append(var**0.5)
            rows.append([float(v) for v in sample[-1]]+means+stds)
        else:
            rows.append([float(v) for v in sample])
    return rows


def _fit_standardizer(train_rows, other_rows):
    """Fit feature scaling on train only, then apply unchanged to held-out sets."""
    width=len(train_rows[0])
    means=[sum(row[j] for row in train_rows)/len(train_rows) for j in range(width)]
    scales=[]
    for j in range(width):
        variance=sum((row[j]-means[j])**2 for row in train_rows)/len(train_rows)
        scales.append(variance**0.5 if variance>1e-12 else 1.0)
    def transform(rows):
        return [[(row[j]-means[j])/scales[j] for j in range(width)] for row in rows]
    return transform(train_rows),transform(other_rows),{"mean":means,"scale":scales,"fit_scope":"train_only"}


def classification_metrics(y_true: Any, predicted: Any, probabilities: Any=None) -> dict[str,Any]:
    """Report class-aware metrics; accuracy alone is insufficient for imbalanced labels."""
    labels=(0,1,2); n=len(y_true)
    if n==0: return {"state":"NO_TEST_SAMPLES"}
    matrix=[[0,0,0] for _ in labels]
    for actual,pred in zip(y_true,predicted):
        if int(actual) in labels and int(pred) in labels:
            matrix[int(actual)][int(pred)]+=1
    recalls=[]; per_class={}
    for label in labels:
        tp=matrix[label][label]
        actual=sum(matrix[label]); predicted_count=sum(matrix[row][label] for row in labels)
        recall=tp/actual if actual else 0.0
        precision=tp/predicted_count if predicted_count else 0.0
        recalls.append(recall)
        per_class[str(label)]={"precision":round(precision,4),"recall":round(recall,4),
                               "support":actual}
    result={"accuracy":round(sum(int(a)==int(b) for a,b in zip(y_true,predicted))/n,4),
            "balanced_accuracy":round(sum(recalls)/3,4),"per_class":per_class,
            "confusion_matrix":matrix}
    if probabilities is not None:
        try:
            # Standard multiclass Brier score: sum over classes, then mean over samples.
            # Do not divide by class count; doing so understated calibration error by 3x.
            brier=sum(sum((float(probabilities[i][j])-(1.0 if int(y_true[i])==j else 0.0))**2
                          for j in labels) for i in range(n))/n
            result["multiclass_brier"]=round(brier,6)
        except (IndexError,TypeError,ValueError):
            result["multiclass_brier"]=None
    return result


def train_xgboost_chronological(X: Any, y: Any, purge_gap: int=3) -> dict[str,Any]:
    """Train optional XGBoost baseline with purged chronological holdout and class weighting."""
    try:
        (Xtr,ytr),(Xv,yv),(Xt,yt)=chronological_split(X,y,purge_gap=purge_gap)
    except ValueError as exc:
        return {"state":"INSUFFICIENT_DATA","trained":False,"reason":str(exc)}
    try:
        try:
            from xgboost import XGBClassifier
        except Exception as exc:
            return {"state":"DEPENDENCY_OR_IMPORT_FAILED","dependency":"xgboost",
                    "trained":False,"reason":type(exc).__name__+": "+str(exc)[:240]}
        tr=_tabularize(Xtr); va=_tabularize(Xv); te=_tabularize(Xt)
        tr_scaled,va_scaled,scaler=_fit_standardizer(tr,va)
        means,scales=scaler["mean"],scaler["scale"]
        te_scaled=[[(row[j]-means[j])/scales[j] for j in range(len(means))] for row in te]
        model=XGBClassifier(n_estimators=250,max_depth=3,learning_rate=.03,
                            subsample=.8,colsample_bytree=.8,objective="multi:softprob",
                            num_class=3,eval_metric="mlogloss",random_state=17,n_jobs=2)
        counts={k:sum(1 for label in ytr if int(label)==k) for k in (0,1,2)}
        weights={k:(len(ytr)/(3*max(1,counts[k]))) for k in (0,1,2)}
        sample_weight=[min(weights[int(label)],6.0) for label in ytr]
        model.fit(tr_scaled,ytr,sample_weight=sample_weight,
                  eval_set=[(va_scaled,yv)],verbose=False)
        pred=model.predict(te_scaled); prob=model.predict_proba(te_scaled)
        metrics=classification_metrics(yt,pred,prob)
        return {"state":"TRAINED_RESEARCH_ONLY","trained":True,"model":model,
                "scaler":scaler,"metrics":metrics,
                "chronological_test_accuracy":metrics["accuracy"],
                "test_samples":len(yt),"shuffle":False,"purge_gap":purge_gap,
                "warning":"یک holdout زمانی است؛ walk-forward تکراری و هزینه معامله همچنان لازم است."}
    except Exception as exc:
        return {"state":"TRAINING_FAILED","trained":False,
                "reason":type(exc).__name__+": "+str(exc)[:240]}


def evaluate_walk_forward(X: Any, y: Any, trainer: Any,
                          min_train: int=160, validation_size: int=40,
                          test_size: int=40, step: int=40,
                          purge_gap: int=3) -> dict[str,Any]:
    """Evaluate a caller-supplied trainer/predictor on repeated chronological folds."""
    folds=walk_forward_indices(len(X),min_train,validation_size,test_size,step,purge_gap)
    if not folds: return {"state":"INSUFFICIENT_FOLDS","folds":0}
    scores=[]; majority_scores=[]
    for fold in folds:
        a,b=fold["train"]; c,d=fold["validation"]; e,g=fold["test"]
        try:
            model=trainer(X[a:b],y[a:b],X[c:d],y[c:d])
            pred=model.predict(X[e:g]); actual=y[e:g]
            scores.append(sum(int(p)==int(t) for p,t in zip(pred,actual))/len(actual))
            majority=max(set(int(value) for value in y[a:b]),
                         key=lambda label:sum(int(value)==label for value in y[a:b]))
            majority_scores.append(sum(int(value)==majority for value in actual)/len(actual))
        except Exception as exc:
            return {"state":"FOLD_FAILED","fold":len(scores),"reason":type(exc).__name__}
    mean=sum(scores)/len(scores)
    std=(sum((x-mean)**2 for x in scores)/len(scores))**0.5
    mean_majority=sum(majority_scores)/len(majority_scores)
    return {"state":"WALK_FORWARD_COMPLETE","folds":len(scores),
            "fold_accuracies":[round(x,4) for x in scores],
            "fold_majority_baselines":[round(x,4) for x in majority_scores],
            "mean_accuracy":round(mean,4),"std_accuracy":round(std,4),
            "mean_majority_baseline":round(mean_majority,4),
            "accuracy_lift_over_majority":round(mean-mean_majority,4),
            "purge_gap":purge_gap,"shuffle":False}


class CNNBiLSTM:
    """Lazy CNN-BiLSTM factory.

    PyTorch is intentionally imported only when a checksum-approved CNN model
    is actually trained or used. Importing the API must not reserve hundreds of
    MB of RAM for an optional research observer.
    """
    def __new__(cls, feature_count: int=len(FEATURE_NAMES), hidden_size: int=48, classes: int=3):
        try:
            import torch  # noqa: F401
            from torch import nn
        except ImportError as exc:
            raise RuntimeError("PyTorch نصب نیست؛ موتور CNN-BiLSTM در این محیط اختیاری و غیرفعال است.") from exc

        class _CNNBiLSTM(nn.Module):
            def __init__(self):
                super().__init__()
                self.conv=nn.Sequential(nn.Conv1d(feature_count,32,3,padding=1),nn.ReLU(),
                                        nn.Conv1d(32,32,3,padding=1),nn.ReLU())
                self.lstm=nn.LSTM(32,hidden_size,batch_first=True,bidirectional=True)
                self.head=nn.Sequential(nn.Linear(hidden_size*2,64),nn.ReLU(),nn.Dropout(.2),
                                        nn.Linear(64,classes))
            def forward(self,x):
                x=self.conv(x.transpose(1,2)).transpose(1,2)
                out,_=self.lstm(x)
                return self.head(out[:,-1,:])
        return _CNNBiLSTM()

def train_cnn_bilstm_chronological(X: Any, y: Any, epochs: int=25,
                                  patience: int=5, purge_gap: int=3) -> dict[str,Any]:
    """Train optional PyTorch CNN-BiLSTM using ordered train/validation/test splits."""
    try:
        import torch
        from torch import nn
    except ImportError:
        return {"state":"DEPENDENCY_MISSING","dependency":"torch","trained":False}
    try:
        torch.manual_seed(17)
        (Xtr,ytr),(Xv,yv),(Xt,yt)=chronological_split(X,y,purge_gap=purge_gap)
        tx=torch.tensor(Xtr,dtype=torch.float32); ty=torch.tensor(ytr,dtype=torch.long)
        vx=torch.tensor(Xv,dtype=torch.float32); vy=torch.tensor(yv,dtype=torch.long)
        testx=torch.tensor(Xt,dtype=torch.float32); testy=torch.tensor(yt,dtype=torch.long)
        mean=tx.mean(dim=(0,1),keepdim=True)
        scale=tx.std(dim=(0,1),unbiased=False,keepdim=True).clamp_min(1e-6)
        tx=(tx-mean)/scale; vx=(vx-mean)/scale; testx=(testx-mean)/scale
        model=CNNBiLSTM(feature_count=tx.shape[2])
        optimizer=torch.optim.AdamW(model.parameters(),lr=0.001,weight_decay=1e-4)
        counts=torch.bincount(ty,minlength=3).float()
        class_weights=(ty.numel()/(3.0*counts.clamp_min(1.0))).clamp(max=6.0)
        loss_fn=nn.CrossEntropyLoss(weight=class_weights)
        best=float("inf"); best_state=None; stale=0
        for _ in range(max(1,epochs)):
            model.train(); optimizer.zero_grad(); loss=loss_fn(model(tx),ty)
            loss.backward(); torch.nn.utils.clip_grad_norm_(model.parameters(),1.0); optimizer.step()
            model.eval()
            with torch.no_grad(): val=float(loss_fn(model(vx),vy).item())
            if val<best:
                best=val; best_state={k:v.detach().clone() for k,v in model.state_dict().items()}; stale=0
            else:
                stale+=1
                if stale>=patience: break
        if best_state: model.load_state_dict(best_state)
        model.eval()
        with torch.no_grad():
            logits=model(testx); probs=torch.softmax(logits,dim=1)
            pred=probs.argmax(dim=1)
            metrics=classification_metrics(yt,pred.tolist(),probs.tolist())
        return {"state":"TRAINED_RESEARCH_ONLY","trained":True,"model":model,
                "metrics":metrics,"chronological_test_accuracy":metrics["accuracy"],"test_samples":len(yt),
                "best_validation_loss":round(best,6),"shuffle":False,"purge_gap":purge_gap,"scaler_fit_scope":"train_only",
                "feature_mean":mean.reshape(-1).tolist(),"feature_scale":scale.reshape(-1).tolist(),
                "class_weights":class_weights.tolist(),
                "warning":"یک آزمون زمانی واحد است؛ برای ارزیابی معتبر به walk-forward تکرارشونده و هزینه معاملات نیاز است."}
    except Exception as exc:
        return {"state":"TRAINING_FAILED","trained":False,"reason":type(exc).__name__}


def predict_from_trained_artifacts(snapshot: dict[str,Any], symbol: str, cycle: str,
                                  artifact_dir: str,
                                  verified_models: list[str] | tuple[str, ...] | set[str] | None = None) -> dict[str,Any]:
    """Load reviewed offline artifacts and return research probabilities only.

    Historical training neutralizes DXY/rates/news until timestamp-aligned
    macro histories exist; live inference does the same to preserve parity.
    """
    allowed = {str(name).strip().lower().replace("-", "_") for name in (verified_models or [])}
    if not allowed:
        return {"state":"NO_CHECKSUM_VERIFIED_MODELS","models":{},"model_errors":{},
                "trade_vote":False,"verified_models":[]}
    root=Path(artifact_dir)
    report_path=root/"training_report.json"
    if not report_path.is_file():
        return {"state":"ARTIFACTS_UNAVAILABLE","trade_vote":False}
    try:
        report=json.loads(report_path.read_text())
        entry=next((x for x in report.get("results",[])
                    if x.get("symbol")==symbol and x.get("cycle")==cycle),None)
        if not entry: return {"state":"MODEL_NOT_FOUND","trade_vote":False}
        cfg=CYCLE_CONFIG.get(cycle)
        if not cfg: return {"state":"UNAVAILABLE","trade_vote":False}
        bars=(((snapshot.get("bars") or {}).get(symbol) or {}).get(cfg["timeframe"]) or [])
        if len(bars)<max(54,24): return {"state":"WAIT","reason":"کندل کافی نیست","trade_vote":False}
        clean_snapshot=dict(snapshot)
        clean_snapshot.pop("dxy",None); clean_snapshot.pop("rate_differentials",None)
        clean_snapshot.pop("news",None)
        sequence=[]
        for j in range(len(bars)-24,len(bars)):
            prefix=dict(clean_snapshot)
            prefix["bars"]={**(clean_snapshot.get("bars") or {}),
                symbol:{**(((clean_snapshot.get("bars") or {}).get(symbol) or {})),
                cfg["timeframe"]:bars[max(0,j-cfg["lookback"]+1):j+1]}}
            item=build_cycle_features(prefix,symbol,cycle)
            if item.get("state")!="FEATURES_READY":
                return {"state":"WAIT","reason":"ویژگی تاریخی قابل محاسبه نیست","trade_vote":False}
            sequence.append(item["features"])
        output={"state":"PREDICTIONS_AVAILABLE","symbol":symbol,"cycle":cycle,
                "timeframe":cfg["timeframe"],"horizon_bars":cfg["horizon_bars"],
                "models":{},"model_errors":{},"trade_vote":False,"calibration":"NOT_CALIBRATED",
                "verified_models":sorted(allowed),
                "warning":"احتمال‌ها صرفاً پژوهشی‌اند؛ سیگنال یا دستور معامله نیستند."}
        cnn_meta=entry.get("cnn_bilstm") or {}
        if "cnn_bilstm" in allowed and cnn_meta.get("inference_eligible") is True and cnn_meta.get("artifact"):
            try:
                import torch
                checkpoint=torch.load(root/cnn_meta["artifact"],map_location="cpu",weights_only=True)
                model=CNNBiLSTM(feature_count=int(checkpoint["feature_count"]))
                model.load_state_dict(checkpoint["state_dict"]); model.eval()
                x=torch.tensor([sequence],dtype=torch.float32)
                mean=torch.tensor(checkpoint["feature_mean"],dtype=torch.float32).view(1,1,-1)
                scale=torch.tensor(checkpoint["feature_scale"],dtype=torch.float32).view(1,1,-1).clamp_min(1e-6)
                with torch.no_grad(): probs=torch.softmax(model((x-mean)/scale),dim=1)[0].tolist()
                output["models"]["cnn_bilstm"]={"DOWN":probs[0],"FLAT":probs[1],"UP":probs[2]}
            except Exception as exc:
                output["model_errors"]["cnn_bilstm"]=type(exc).__name__
        xgb_meta=entry.get("xgboost") or {}
        if "xgboost" in allowed and xgb_meta.get("inference_eligible") is True and xgb_meta.get("artifact") and xgb_meta.get("scaler"):
            try:
                import xgboost as xgb
                scaler=xgb_meta["scaler"]; rows=_tabularize([sequence])
                mean=scaler["mean"]; scale=scaler["scale"]
                scaled=[[(row[j]-mean[j])/scale[j] for j in range(len(mean))] for row in rows]
                booster=xgb.Booster()
                booster.load_model(str(root/xgb_meta["artifact"]))
                probs=booster.predict(xgb.DMatrix(scaled))[0]
                output["models"]["xgboost"]={"DOWN":float(probs[0]),"FLAT":float(probs[1]),"UP":float(probs[2])}
            except Exception as exc:
                output["model_errors"]["xgboost"]=type(exc).__name__
        usable=[v for v in output["models"].values()
                if isinstance(v,dict) and all(k in v for k in ("DOWN","FLAT","UP"))]
        if len(usable)==2:
            output["ensemble"]={k:(usable[0][k]+usable[1][k])/2
                                for k in ("DOWN","FLAT","UP")}
            output["ensemble"]["weights"]="equal_research_only"
            output["ensemble"]["trade_vote"]=False
        if not usable: output["state"]="NO_RESEARCH_MODEL_PASSED_VALIDATION"
        output["macro_context_used"]=False
        return output
    except Exception as exc:
        return {"state":"ARTIFACT_READ_FAILED","reason":type(exc).__name__,"trade_vote":False}


def model_readiness() -> dict[str,Any]:
    try:
        import torch
        torch_ready=True
    except ImportError: torch_ready=False
    try:
        import xgboost
        xgb_ready=True
    except ImportError: xgb_ready=False
    return {"state":"ARCHITECTURES_DEFINED_NOT_TRAINED",
            "cycles":CYCLE_CONFIG,"cnn_bilstm_dependency_available":torch_ready,
            "xgboost_dependency_available":xgb_ready,"trained_weights_available":False,"walk_forward_supported":True,
            "note":"هیچ مدل آموزش‌دیده یا وزن آماده‌ای در مخزن ادعا نمی‌شود."}
