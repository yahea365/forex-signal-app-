"""Chronological, cost-gated EMA baseline evaluation; never places orders."""
from __future__ import annotations
from math import isfinite
from statistics import mean

def evaluate_ema_baseline(candles: list[dict], *, round_trip_cost_pips: float | None,
                          swap_pips_per_bar: float | None = None, pip_size: float = 0.0001,
                          fast_period: int = 12, slow_period: int = 26, hold_bars: int = 4,
                          min_trades: int = 30) -> dict:
    if round_trip_cost_pips is None or swap_pips_per_bar is None:
        return {"status":"COSTS_NOT_CONFIGURED","evidence_state":"RESEARCH_ONLY","trades":0}
    if (not isfinite(float(round_trip_cost_pips)) or not isfinite(float(swap_pips_per_bar))
            or round_trip_cost_pips < 0 or pip_size <= 0 or hold_bars < 1):
        raise ValueError("Invalid transaction-cost or backtest configuration.")
    rows=sorted(candles,key=lambda x:int(x["ts"]))
    closes=[float(x["close"]) for x in rows]
    if len(closes) < slow_period + hold_bars + 20:
        return {"status":"INSUFFICIENT_HISTORY","evidence_state":"RESEARCH_ONLY","trades":0}
    alpha_fast=2/(fast_period+1); alpha_slow=2/(slow_period+1)
    ef=closes[0]; es=closes[0]; fast=[]; slow=[]
    for price in closes:
        ef=alpha_fast*price+(1-alpha_fast)*ef
        es=alpha_slow*price+(1-alpha_slow)*es
        fast.append(ef); slow.append(es)
    # Strict chronological holdout: the first 70% is warm-up/training history.
    split=max(slow_period+2,int(len(rows)*0.70))
    trades=[]
    i=split
    while i + hold_bars < len(rows)-1:
        prior=fast[i-1]-slow[i-1]
        current=fast[i]-slow[i]
        side=1 if prior<=0 and current>0 else -1 if prior>=0 and current<0 else 0
        if not side:
            i+=1; continue
        entry=float(rows[i+1].get("open",rows[i+1]["close"]))
        exit_price=float(rows[i+1+hold_bars]["close"])
        gross=side*(exit_price-entry)/pip_size
        cost=float(round_trip_cost_pips)+float(swap_pips_per_bar)*hold_bars
        net=gross-cost
        trades.append(net)
        i += hold_bars + 1
    if not trades:
        return {"status":"NO_TEST_TRADES","evidence_state":"RESEARCH_ONLY","trades":0,"holdout_start_ts":rows[split]["ts"]}
    wins=[x for x in trades if x>0]
    gains=sum(x for x in trades if x>0)
    losses=abs(sum(x for x in trades if x<0))
    return {"status":"EVALUATED" if len(trades)>=min_trades else "INSUFFICIENT_TEST_SAMPLES",
            "evidence_state":"RESEARCH_ONLY","strategy":"EMA_CROSS_BASELINE",
            "holdout_start_ts":int(rows[split]["ts"]),"trades":len(trades),
            "win_rate":len(wins)/len(trades),"mean_net_pips":mean(trades),
            "net_expectancy_pips":mean(trades),"profit_factor":gains/losses if losses else None,
            "round_trip_cost_pips":float(round_trip_cost_pips),
            "swap_pips_per_bar":float(swap_pips_per_bar),"hold_bars":hold_bars,
            "costs_included":True,"approval":"NOT_APPROVED_RESEARCH_ONLY"}
