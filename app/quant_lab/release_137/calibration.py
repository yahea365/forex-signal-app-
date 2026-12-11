"""Chronological probability calibration; never trains directional model weights."""
from __future__ import annotations
from typing import Any
import math

def calibrate_chronologically(rows: list[dict[str, Any]], *, horizon_bars: int,
                              min_train: int = 200, min_test: int = 100,
                              test_fraction: float = 0.20) -> dict[str, Any]:
    clean=[]
    for row in rows:
        try:
            ts=int(row["timestamp_ms"]); p=float(row["probability"]); y=int(row["label"])
            if ts>0 and math.isfinite(p) and 0<=p<=1 and y in (0,1): clean.append((ts,p,y))
        except (KeyError,TypeError,ValueError,OverflowError): continue
    clean.sort(key=lambda x:x[0])
    if len(clean)<min_train+min_test+max(0,int(horizon_bars)):
        return {"state":"INSUFFICIENT_DATA","samples":len(clean),"approved":False}
    split=max(min_train,int(len(clean)*(1-test_fraction)))
    embargo=max(1,int(horizon_bars))
    train=clean[:max(0,split-embargo)]
    test=clean[split:]
    if len(train)<min_train or len(test)<min_test:
        return {"state":"INSUFFICIENT_CHRONOLOGICAL_HOLDOUT","train":len(train),"test":len(test),"approved":False}
    if len({x[2] for x in train})<2 or len({x[2] for x in test})<2:
        return {"state":"MISSING_CLASS_IN_SPLIT","train":len(train),"test":len(test),"approved":False}
    try:
        from sklearn.isotonic import IsotonicRegression
        model=IsotonicRegression(out_of_bounds="clip").fit([x[1] for x in train],[x[2] for x in train])
        calibrated=[float(model.predict([x[1]])[0]) for x in test]
    except Exception as exc:
        return {"state":"CALIBRATOR_UNAVAILABLE","reason":type(exc).__name__,"approved":False}
    brier=sum((p-y)**2 for p,(_,_,y) in zip(calibrated,test))/len(test)
    raw_brier=sum((p-y)**2 for _,p,y in test)/len(test)
    return {"state":"EVALUATED_NOT_PROMOTED","train_samples":len(train),"test_samples":len(test),
            "embargo_bars":embargo,"raw_brier":round(raw_brier,6),"calibrated_brier":round(brier,6),
            "approved":False,"policy":"RESEARCH_ONLY_REQUIRES_INDEPENDENT_REVIEW"}
