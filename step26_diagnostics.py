#!/usr/bin/env python3
"""Step 26: cost sensitivity, trade segmentation and block-bootstrap diagnostics.
Research only. Uses historical matched BID/ASK M15; hypothetical extra costs are
scenarios, not claims about the user's broker. No live signals or orders.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime, timezone
import math, random, statistics
import bid_ask_backtest_v1 as ba
import forex_dual_research_2y_audit as research
import validate_walkforward_step25 as wf

# Frozen scenario assumptions solely to expose sensitivity. Actual broker costs unknown.
COST_SCENARIOS_PIPS = (0.0, 0.5, 1.0, 1.5)
BOOTSTRAP_REPS = 3000
BLOCK_LEN = 10
SEED = 2605


def atr_regime(atr_values, i):
    # Causal rolling rank: compare current ATR only with preceding 500 observations.
    lo=max(0,i-500); hist=[float(x['atr']) for x in atr_values[lo:i] if x.get('atr') and x['atr']>0]
    cur=float(atr_values[i].get('atr') or 0)
    if cur<=0 or len(hist)<50: return 'UNKNOWN'
    rank=sum(x<=cur for x in hist)/len(hist)
    return 'LOW' if rank<1/3 else ('MID' if rank<2/3 else 'HIGH')


def trade_metrics(trades):
    vals=[float(t['net']) for t in trades]
    if not vals: return {'n':0,'net':0.0,'mean':None,'median':None,'pf':None,'win_pct':None}
    wins=sum(x for x in vals if x>0); losses=-sum(x for x in vals if x<0)
    return {'n':len(vals),'net':sum(vals),'mean':statistics.mean(vals),
            'median':statistics.median(vals),'pf':wins/losses if losses else (math.inf if wins else None),
            'win_pct':100*sum(x>0 for x in vals)/len(vals)}


def block_bootstrap_mean_ci(values, reps=BOOTSTRAP_REPS, block_len=BLOCK_LEN, seed=SEED):
    """Circular moving-block bootstrap percentile CI for mean trade return."""
    n=len(values)
    if n<20: return None
    rng=random.Random(seed); means=[]; blocks=math.ceil(n/block_len)
    for _ in range(reps):
        sample=[]
        for __ in range(blocks):
            start=rng.randrange(n)
            sample.extend(values[(start+j)%n] for j in range(block_len))
        sample=sample[:n]
        means.append(sum(sample)/n)
    means.sort()
    return (means[int(.025*(reps-1))],means[int(.975*(reps-1))])


def enrich(trades, paired, m15):
    out=[]
    for t in trades:
        i=t['entry_i']; dt=datetime.fromtimestamp(t['entry_ts']/1000,tz=timezone.utc)
        z=dict(t); z['weekday']=dt.strftime('%a'); z['hour_utc']=dt.hour
        z['atr_regime']=atr_regime(m15,i)
        out.append(z)
    return out


def segment_report(trades, key):
    groups=defaultdict(list)
    for t in trades: groups[t[key]].append(t)
    print(f'  BY_{key.upper()}:')
    for label, rows in sorted(groups.items(), key=lambda x:str(x[0])):
        m=trade_metrics(rows)
        print(f"    {label}: n={m['n']} net={m['net']:+.1f} mean={m['mean']:+.3f} median={m['median']:+.3f} PF={m['pf']}")


def main():
    print('STEP 26 | COST SENSITIVITY + TRADE SEGMENTATION + BLOCK BOOTSTRAP')
    print('Historical spread is included via matched BID/ASK fills. Extra-cost values below are hypothetical pips/round-turn, NOT broker estimates.')
    for symbol,(bf,af) in ba.FILES.items():
        paired=ba.load_pair(bf,af)
        bid=[{'ts':x['ts'],'open':x['b_open'],'high':x['b_high'],'low':x['b_low'],'close':x['b_close']} for x in paired]
        m15=research.indicators(bid)
        htf={'H1':research.aggregate(bid,60),'H4':research.aggregate(bid,240),'D1':research.aggregate(bid,1440)}
        signals=research.build_signals(m15,htf)
        sr_signals,_=__import__('validate_sr_step24').apply_sr_gates(m15,signals)
        combo,_=wf.gate_signals(paired,sr_signals,symbol,use_spread=True,use_session=True)
        oos_start=int(len(paired)*0.40)
        print(f'\n[{symbol}] matched_bars={len(paired)} OOS_entry_start={oos_start} combo_candidates={len(combo)}')
        for strat in ('SCALP','SWING'):
            horizon=8 if strat=='SCALP' else 48
            raw=ba.run_bidask(paired,combo,strat,oos_start,len(paired),reject_gap_crossing=True,extra_cost_pips=0.0)
            trades=enrich(raw,paired,m15)
            print(f' {strat}: trades={len(trades)}')
            for cost in COST_SCENARIOS_PIPS:
                rows=ba.run_bidask(paired,combo,strat,oos_start,len(paired),reject_gap_crossing=True,extra_cost_pips=cost)
                m=trade_metrics(rows)
                print(f"  COST={cost:.1f} pip/RT: n={m['n']} net={m['net']:+.1f} mean={m['mean']:+.3f} median={m['median']:+.3f} PF={m['pf']}")
            if trades:
                for key in ('side','weekday','hour_utc','atr_regime'):
                    segment_report(trades,key)
                vals=[t['net'] for t in trades]
                ci=block_bootstrap_mean_ci(vals)
                print(f'  ZERO_EXTRA_COST_MEAN_CI95_BLOCK_BOOTSTRAP={ci} (block={BLOCK_LEN}, reps={BOOTSTRAP_REPS}, seed={SEED})')
                # Largest winners concentration: fraction of positive net from top 5 trades.
                positive=sorted((x for x in vals if x>0),reverse=True)
                gross=sum(positive)
                top5=sum(positive[:5])
                print(f'  TOP5_WINNER_SHARE_OF_GROSS_WINS={top5/gross:.3f}' if gross>0 else '  NO_GROSS_WINNERS')
    print('\nLIMITATIONS: extra cost scenarios are hypothetical; no broker commission/swap/slippage schedule supplied. Bootstrap CI is descriptive and assumes blocks of 10 consecutive trades; it does not establish edge. UTC day/hour omit DST/broker-session mapping. Research generator differs from live engine. No strategy approved for live use.')

if __name__=='__main__': main()
