"""Family/context-isolated walk-forward evaluation with untouched holdout."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Sequence

@dataclass(frozen=True)
class PredictionOutcome:
    outcome_id: str
    family: str
    symbol: str
    session: str
    regime: str
    timestamp: str
    predicted_probability: float
    realized_win: bool
    net_return_bps: float
    split: str
    preregistration_id: str
    source_ids: tuple[str, ...]

def validate_rows(rows: Sequence[PredictionOutcome]) -> None:
    for r in rows:
        if r.family not in ("SCALP","SWING","MULTI_DAY","FUTURE_TURNING_POINT"):
            raise ValueError("Unknown family")
        if not all((r.outcome_id,r.symbol,r.session,r.regime,r.timestamp,r.preregistration_id,r.source_ids)):
            raise ValueError("Missing identity, context or provenance")
        if not 0 <= r.predicted_probability <= 1:
            raise ValueError("Probability outside [0,1]")
        if r.split not in ("TRAIN","VALIDATION","OOS","HOLDOUT"):
            raise ValueError("Unknown split")

def metrics(rows: Sequence[PredictionOutcome]) -> dict[str,float]:
    if not rows:
        return {"n":0,"win_rate":0,"net_expectancy_bps":0,"brier_score":0,"calibration_error":0}
    labels=[1.0 if r.realized_win else 0.0 for r in rows]
    brier=sum((r.predicted_probability-y)**2 for r,y in zip(rows,labels))/len(rows)
    ece=0.0
    for low in (0.0,.2,.4,.6,.8):
        bucket=[r for r in rows if low <= r.predicted_probability < low+.2 or
                (low == .8 and r.predicted_probability == 1)]
        if bucket:
            avgp=sum(r.predicted_probability for r in bucket)/len(bucket)
            avgy=sum(1.0 if r.realized_win else 0.0 for r in bucket)/len(bucket)
            ece += len(bucket)/len(rows)*abs(avgp-avgy)
    return {"n":len(rows),"win_rate":sum(labels)/len(labels),
            "net_expectancy_bps":sum(r.net_return_bps for r in rows)/len(rows),
            "brier_score":brier,"calibration_error":ece}

def evaluate_walk_forward(rows: Sequence[PredictionOutcome], minimum_oos_n: int=100,
                          minimum_holdout_n: int=100) -> dict[str,object]:
    validate_rows(rows)
    contexts={(r.family,r.symbol,r.session,r.regime) for r in rows}
    if len(contexts)!=1:
        raise ValueError("Cannot pool families or market contexts")
    ids=[r.outcome_id for r in rows]
    if len(ids)!=len(set(ids)):
        raise ValueError("Duplicate outcome IDs")
    train=[r for r in rows if r.split=="TRAIN"]
    validation=[r for r in rows if r.split=="VALIDATION"]
    oos=[r for r in rows if r.split=="OOS"]
    holdout=[r for r in rows if r.split=="HOLDOUT"]
    if not train or not validation:
        raise ValueError("Train and validation splits are required")
    if set(r.timestamp for r in train)&set(r.timestamp for r in oos+holdout):
        raise ValueError("Train/OOS/holdout timestamps overlap")
    if set(r.timestamp for r in oos)&set(r.timestamp for r in holdout):
        raise ValueError("OOS and holdout timestamps overlap")
    gates={"train_present":bool(train),"validation_present":bool(validation),
        "oos_minimum_sample":len(oos)>=minimum_oos_n,
        "untouched_holdout_minimum_sample":len(holdout)>=minimum_holdout_n,
        "oos_after_validation":max(r.timestamp for r in validation)<min((r.timestamp for r in oos),default="~"),
        "holdout_after_oos":max((r.timestamp for r in oos),default="")<min((r.timestamp for r in holdout),default="~"),
        "all_preregistered":all(bool(r.preregistration_id) for r in rows),
        "all_source_provenance":all(bool(r.source_ids) for r in rows)}
    return {"context":next(iter(contexts)),"train":metrics(train),"validation":metrics(validation),
        "oos":metrics(oos),"untouched_holdout":metrics(holdout),"gates":gates,
        "research_pass":all(gates.values()),"production_promotion":False,"shadow_only":True,
        "limitations":["Temporal dependence needs block bootstrap",
        "Multiple candidate/model testing needs correction",
        "Win rate is not a substitute for net expectancy or tail-risk review"]}
