#!/usr/bin/env python3
"""Step 25: fixed-rule walk-forward and spread/session diagnostics.
Research only; matched historical BID/ASK M15. No broker orders.
Rules are declared before evaluation and are not optimized on test folds.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime, timezone
import math
import bid_ask_backtest_v1 as ba
import forex_dual_research_2y_audit as research
import validate_sr_step24 as sr

# Frozen conservative research gates, not broker-specific guarantees.
SPREAD_CAP_PIPS = {'EUR/USD': 2.0, 'GBP/USD': 3.0}
# UTC approximation only; seasonal DST shifts mean this is not a precise local-session map.
LIQUID_UTC_HOURS = set(range(7, 17))
INITIAL_WARMUP_FRACTION = 0.40
FOLD_FRACTION = 0.10


def utc_hour(ts_ms: int) -> int:
    return datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).hour


def spread_pips(row) -> float:
    return (row['a_open'] - row['b_open']) / ba.PIP


def gate_signals(paired, signals, symbol, use_spread=False, use_session=False):
    cap = SPREAD_CAP_PIPS[symbol]
    kept=[]; rejected={'spread':0,'session':0}
    for sig in signals:
        row=paired[sig['entry_i']]
        if use_spread and spread_pips(row) > cap:
            rejected['spread'] += 1; continue
        if use_session and utc_hour(row['ts']) not in LIQUID_UTC_HOURS:
            rejected['session'] += 1; continue
        kept.append(sig)
    return kept,rejected


def session_name(hour):
    if 0 <= hour < 7: return 'ASIA_00_06'
    if 7 <= hour < 12: return 'LONDON_07_11_UTC'
    if 12 <= hour < 17: return 'NY_12_16_UTC'
    if 17 <= hour < 22: return 'LATE_17_21_UTC'
    return 'ROLLOVER_22_23_UTC'


def spread_diagnostics(paired):
    groups=defaultdict(list)
    for row in paired:
        groups[session_name(utc_hour(row['ts']))].append(spread_pips(row))
    out={}
    for name,vals in sorted(groups.items()):
        vals.sort()
        pct=lambda p: vals[min(len(vals)-1,int((len(vals)-1)*p))]
        out[name]={'bars':len(vals),'median':pct(.5),'p90':pct(.9),'p99':pct(.99),'max':vals[-1]}
    return out


def fold_bounds(n):
    start=int(n*INITIAL_WARMUP_FRACTION)
    width=max(1,int(n*FOLD_FRACTION))
    folds=[]
    for k in range(6):
        lo=start+k*width
        hi=min(n, start+(k+1)*width)
        if lo < n and hi > lo: folds.append((k+1,lo,hi))
    return folds


def aggregate_trade_metrics(trades):
    m=sr.metrics(trades)
    if m['n']:
        m['avg_win_pips']=sum(t['net'] for t in trades if t['net']>0)/max(1,sum(t['net']>0 for t in trades))
        m['avg_loss_pips']=sum(t['net'] for t in trades if t['net']<0)/max(1,sum(t['net']<0 for t in trades))
    return m


def main():
    print('STEP 25 | SIX-BLOCK WALK-FORWARD | FIXED SPREAD/UTC SESSION GATES')
    print('Execution: matched historical BID/ASK; historical spread embedded. Commission/swap/slippage unknown and NOT included.')
    print(f'Fixed caps: {SPREAD_CAP_PIPS}; UTC liquid hours: 07:00-16:59 (DST approximation, not broker session guarantee).')
    for symbol,(bid_name,ask_name) in ba.FILES.items():
        paired=ba.load_pair(bid_name,ask_name)
        bid=[{'ts':x['ts'],'open':x['b_open'],'high':x['b_high'],'low':x['b_low'],'close':x['b_close']} for x in paired]
        m15=research.indicators(bid)
        htf={'H1':research.aggregate(bid,60),'H4':research.aggregate(bid,240),'D1':research.aggregate(bid,1440)}
        signals=research.build_signals(m15,htf)
        sr_signals,sr_blocked=sr.apply_sr_gates(m15,signals)
        spread_signals,spread_rej=gate_signals(paired,sr_signals,symbol,use_spread=True)
        combo_signals,combo_rej=gate_signals(paired,sr_signals,symbol,use_spread=True,use_session=True)
        print(f'\n[{symbol}] bars={len(paired)} signals={len(signals)} SR={len(sr_signals)} SR+spread={len(spread_signals)} SR+spread+UTC-session={len(combo_signals)}')
        print(f'  SR blocked={dict(sr_blocked)} spread rejected={spread_rej} combo rejected={combo_rej}')
        print('  SPREAD_BY_UTC_SESSION=',spread_diagnostics(paired))
        folds=fold_bounds(len(paired))
        for strat in ('SCALP','SWING'):
            print(f'  {strat}:')
            all_trades=defaultdict(list)
            for fold,lo,hi in folds:
                variants={'BASE':signals,'SR':sr_signals,'SR_SPREAD':spread_signals,'SR_SPREAD_SESSION':combo_signals}
                fold_out=[]
                for name,sigs in variants.items():
                    horizon=8 if strat=='SCALP' else 48
                    exit_limit=min(len(paired),hi+horizon)
                    trades=ba.run_bidask(paired,sigs,strat,lo,exit_limit,entry_stop=hi,reject_gap_crossing=True)
                    all_trades[name].extend(trades)
                    m=aggregate_trade_metrics(trades)
                    fold_out.append(f"{name}:n={m['n']},net={m['net_pips']:+.1f},PF={'NA' if m['pf'] is None else round(m['pf'],2)},avg={'NA' if m['avg_pips'] is None else round(m['avg_pips'],2)}")
                print(f'    fold{fold} [{lo}:{hi}] ' + ' | '.join(fold_out))
            print('    AGGREGATE:')
            for name,trades in all_trades.items():
                m=aggregate_trade_metrics(trades)
                print(f"      {name}: n={m['n']} win={m['win_pct'] if m['win_pct'] is not None else 'NA'} net={m['net_pips']:+.1f} avg={m['avg_pips'] if m['avg_pips'] is not None else 'NA'} PF={m['pf'] if m['pf'] is not None else 'NA'} maxDD={m['max_dd_pips']:.1f}")
    print('\nLIMITATIONS: folds are sequential fixed 10% OOS blocks after 40% warmup; no parameter tuning. UTC session proxy ignores DST/broker time. Historical spread only; commission, swap, slippage and live-feed quality unverified. Research generator differs from live signal engine. No strategy approved for live use.')

if __name__=='__main__':
    main()
