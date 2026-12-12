#!/usr/bin/env python3
"""Research backtest with timestamp-matched BID/ASK M15 OHLC.
No broker orders. Includes historical spread through executable-side fills;
commission, swap and slippage remain configurable/unknown.
"""
import csv
import math
from pathlib import Path
import forex_dual_research_2y_audit as research

ROOT = Path(__file__).resolve().parent / 'history'
FILES = {
    'EUR/USD': ('eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv', 'eurusd-m15-ask-2y.csv'),
    'GBP/USD': ('gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv', 'gbpusd-m15-ask-2y.csv'),
}
PIP = 0.0001
PIP_BY_SYMBOL = {'EURUSD': 0.0001, 'GBPUSD': 0.0001, 'USDJPY': 0.01}
EXTRA_COST_PIPS_PER_ROUND_TURN = 0.0  # set only when broker commission is known


def load_pair(bid_name, ask_name):
    def load(name):
        rows = {}
        with (ROOT / name).open(encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                ts = int(float(r['timestamp']))
                rows[ts] = {k: float(r[k]) for k in ('open','high','low','close')}
        return rows
    bid, ask = load(bid_name), load(ask_name)
    common = sorted(set(bid) & set(ask))
    if len(common) != len(bid) or len(common) != len(ask):
        raise ValueError(f'BID/ASK timestamps not perfectly aligned: bid={len(bid)} ask={len(ask)} matched={len(common)}')
    paired=[]
    for ts in common:
        b,a=bid[ts],ask[ts]
        if any(a[k] < b[k] for k in ('open','high','low','close')):
            raise ValueError(f'ASK below BID at {ts}')
        paired.append({'ts':ts, **{f'b_{k}':v for k,v in b.items()}, **{f'a_{k}':v for k,v in a.items()}})
    return paired


def run_bidask(paired, signals, strategy, start, stop, *, entry_stop=None, reject_gap_crossing=False, extra_cost_pips=None, pip_size=PIP):
    """Simulate matched BID/ASK fills.

    `stop` is the exclusive exit-data boundary. `entry_stop` optionally limits
    signal entries to an earlier exclusive boundary, allowing fold-end trades
    to use subsequent bars for exits without admitting later-fold entries.
    When requested, an M15 timestamp gap closes at the previous available
    executable close instead of silently simulating through missing data.
    """
    if entry_stop is None:
        entry_stop = stop
    if not (0 <= start <= entry_stop <= stop <= len(paired)):
        raise ValueError('invalid entry/exit boundaries')
    if extra_cost_pips is None:
        extra_cost_pips = EXTRA_COST_PIPS_PER_ROUND_TURN
    if not isinstance(pip_size, (int, float)) or isinstance(pip_size, bool) or not math.isfinite(float(pip_size)) or pip_size <= 0:
        raise ValueError('pip_size must be finite and positive')
    pip_size = float(pip_size)
    if not isinstance(extra_cost_pips, (int, float)) or extra_cost_pips < 0:
        raise ValueError('extra_cost_pips must be a non-negative number')
    trades=[]; next_free=start
    for s in signals:
        if s['strategy'] != strategy: continue
        i=s['entry_i']
        if i < start or i >= entry_stop or i < next_free: continue
        side=s['side']; atr=s['atr']; sig_i=s['i']
        entry = paired[i]['a_open'] if side=='BUY' else paired[i]['b_open']
        if strategy == 'SCALP':
            dist=max(.9*atr,2*pip_size); target_dist=1.5*dist; horizon=8
        else:
            prev=paired[max(0,sig_i-8):sig_i]
            if len(prev)<8: continue
            swing_stop=(min(x['b_low'] for x in prev)-.20*atr if side=='BUY'
                        else max(x['b_high'] for x in prev)+.20*atr)
            dist=(entry-swing_stop if side=='BUY' else swing_stop-entry)
            if dist < .65*atr or dist > 2.8*atr: continue
            target_dist=2.2*dist; horizon=48
        sl=entry-dist if side=='BUY' else entry+dist
        tp=entry+target_dist if side=='BUY' else entry-target_dist
        last=min(stop-1,len(paired)-1,i+horizon-1)
        if last<i: continue
        exitp=None; reason='TIME'; exit_i=last
        for j in range(i,last+1):
            x=paired[j]
            if reject_gap_crossing and j > i and x['ts'] - paired[j-1]['ts'] != 15*60*1000:
                prev=paired[j-1]
                exitp=prev['b_close'] if side=='BUY' else prev['a_close']
                reason='DATA_GAP'; exit_i=j-1; break
            # Exit side is BID for longs, ASK for shorts.
            if side=='BUY':
                op,hi,lo,cl=x['b_open'],x['b_high'],x['b_low'],x['b_close']
                hit_sl=lo<=sl; hit_tp=hi>=tp
                if hit_sl and hit_tp:
                    exitp=min(op,sl) if op<=sl else sl; reason='SL_BOTH'; exit_i=j; break
                if hit_sl:
                    exitp=op if op<sl else sl; reason='GAP_SL' if op<sl else 'SL'; exit_i=j; break
                if hit_tp:
                    exitp=op if op>tp else tp; reason='GAP_TP' if op>tp else 'TP'; exit_i=j; break
            else:
                op,hi,lo,cl=x['a_open'],x['a_high'],x['a_low'],x['a_close']
                hit_sl=hi>=sl; hit_tp=lo<=tp
                if hit_sl and hit_tp:
                    exitp=max(op,sl) if op>=sl else sl; reason='SL_BOTH'; exit_i=j; break
                if hit_sl:
                    exitp=op if op>sl else sl; reason='GAP_SL' if op>sl else 'SL'; exit_i=j; break
                if hit_tp:
                    exitp=op if op<tp else tp; reason='GAP_TP' if op<tp else 'TP'; exit_i=j; break
        if exitp is None:
            x=paired[last]; exitp=x['b_close'] if side=='BUY' else x['a_close']
        gross=((exitp-entry) if side=='BUY' else (entry-exitp))/pip_size
        net=gross-float(extra_cost_pips)
        trades.append({'net':net,'gross_pips':gross,'extra_cost_pips':float(extra_cost_pips),
                       'reason':reason,'side':side,'strategy':strategy,
                       'entry_i':i,'exit_i':exit_i,'entry_ts':paired[i]['ts'],
                       'exit_ts':paired[exit_i]['ts']})
        next_free=exit_i+1
    return trades


def report(trades):
    if not trades:
        print('بدون معامله'); return
    vals=[x['net'] for x in trades]; wins=sum(x>0 for x in vals)
    gross_win=sum(x for x in vals if x>0); gross_loss=abs(sum(x for x in vals if x<0))
    pf=gross_win/gross_loss if gross_loss else float('inf')
    curve=peak=dd=0
    for v in vals:
        curve+=v; peak=max(peak,curve); dd=max(dd,peak-curve)
    print(f'N={len(vals)} | win={wins/len(vals)*100:.1f}% | net={sum(vals):+.1f} pip | avg={sum(vals)/len(vals):+.2f} | PF={pf:.2f} | DD={dd:.1f} pip')
    print('exits:', ', '.join(f'{r}={sum(t["reason"]==r for t in trades)}' for r in sorted({t['reason'] for t in trades})))


def main():
    print('BID/ASK matched M15 execution simulation | spread included | no order execution')
    print(f'Extra commission/slippage deduction: {EXTRA_COST_PIPS_PER_ROUND_TURN:.2f} pip round turn')
    for symbol,(bf,af) in FILES.items():
        paired=load_pair(bf,af)
        bid=[{'ts':x['ts'],'open':x['b_open'],'high':x['b_high'],'low':x['b_low'],'close':x['b_close']} for x in paired]
        bid=research.indicators(bid)
        htf={'H1':research.aggregate(bid,60),'H4':research.aggregate(bid,240),'D1':research.aggregate(bid,1440)}
        sig=research.build_signals(bid,htf)
        n=len(bid); a=int(n*research.SPLITS[0]); b=int(n*(research.SPLITS[0]+research.SPLITS[1]))
        print(f'\n=== {symbol}: matched bars={len(paired)} ===')
        for label,lo,hi in (('validation',a,b),('out_of_sample',b,n)):
            print(label)
            for strat in ('SCALP','SWING'):
                print(strat,end=' | '); report(run_bidask(paired,sig,strat,lo,hi))

if __name__=='__main__': main()
