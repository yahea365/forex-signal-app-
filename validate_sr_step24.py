#!/usr/bin/env python3
"""Causal, research-only A/B validation of step-23 S/R gates.
Uses matched historical BID/ASK M15 OHLC. No orders are sent.
S/R parameters are frozen to step-23 values; no test-set tuning.
"""
from __future__ import annotations
import math
from collections import Counter
from pathlib import Path
import bid_ask_backtest_v1 as ba
import forex_dual_research_2y_audit as research
from market_context_v1 import market_structure

PIP = ba.PIP
SPLITS = (0.60, 0.20, 0.20)


def data_audit(paired):
    ts = [x['ts'] for x in paired]
    gaps = Counter((ts[i] - ts[i-1]) // 60000 for i in range(1, len(ts)))
    spreads = [(x['a_open'] - x['b_open']) / PIP for x in paired]
    bad = sum(1 for x in paired if any(
        x[f'{s}_{k}'] < x[f'{s}_low'] or x[f'{s}_{k}'] > x[f'{s}_high']
        for s in ('a', 'b') for k in ('open', 'close')))
    q = sorted(spreads)
    pct = lambda p: q[min(len(q)-1, int((len(q)-1)*p))]
    return {
        'bars': len(paired), 'duplicate_timestamps': len(ts)-len(set(ts)),
        'non_15m_gaps': sum(v for k,v in gaps.items() if k != 15),
        'gap_135m': gaps.get(135, 0), 'bad_ohlc': bad,
        'spread_median': pct(.50), 'spread_p90': pct(.90),
        'spread_p99': pct(.99), 'spread_max': q[-1],
    }


def apply_sr_gates(m15, signals):
    """Apply step-23-style gates using only bars available at signal close."""
    kept, blocked = [], Counter()
    for sig in signals:
        i = sig['i']
        # Same bounded lookback and pivot confirmation convention as step 23.
        rows = m15[max(0, i-119):i+1]
        if len(rows) < 20:
            kept.append(sig); continue
        ctx = market_structure(rows, lookback=120)
        atr = float(ctx.get('atr') or 0)
        if atr <= 0:
            blocked['invalid_atr'] += 1; continue
        side = sig['side']
        entry_ref = float(m15[i]['close'])
        support_zones = ctx.get('support_zones') or []
        resistance_zones = ctx.get('resistance_zones') or []
        support = support_zones[0] if support_zones else None
        resistance = resistance_zones[0] if resistance_zones else None
        if side == 'BUY' and ctx.get('resistance') is not None:
            if float(ctx['resistance']) - entry_ref < .5 * atr:
                blocked['buy_resistance_too_close'] += 1; continue
        if side == 'SELL' and ctx.get('support') is not None:
            if entry_ref - float(ctx['support']) < .5 * atr:
                blocked['sell_support_too_close'] += 1; continue
        recent = rows[-5:]
        if side == 'BUY' and support and float(support.get('distance_atr') or 99) <= .75:
            touched = min(float(x['low']) for x in recent) <= float(support['upper']) + .15*atr
            reclaimed = float(rows[-1]['close']) > float(support['upper'])
            if touched and not reclaimed:
                blocked['buy_touch_without_reclaim'] += 1; continue
        if side == 'SELL' and resistance and float(resistance.get('distance_atr') or 99) <= .75:
            touched = max(float(x['high']) for x in recent) >= float(resistance['lower']) - .15*atr
            rejected = float(rows[-1]['close']) < float(resistance['lower'])
            if touched and not rejected:
                blocked['sell_touch_without_rejection'] += 1; continue
        kept.append(sig)
    return kept, blocked


def metrics(trades):
    vals = [x['net'] for x in trades]
    if not vals:
        return {'n':0,'win_pct':None,'net_pips':0.0,'avg_pips':None,'pf':None,'max_dd_pips':0.0}
    wins = [x for x in vals if x > 0]
    losses = [x for x in vals if x < 0]
    curve = peak = dd = 0.0
    for v in vals:
        curve += v; peak = max(peak, curve); dd = max(dd, peak-curve)
    return {'n':len(vals),'win_pct':100*len(wins)/len(vals),'net_pips':sum(vals),
            'avg_pips':sum(vals)/len(vals),
            'pf':sum(wins)/abs(sum(losses)) if losses else math.inf,
            'max_dd_pips':dd}


def run():
    print('STEP 24 | CAUSAL S/R A/B | historical BID/ASK | frozen step-23 thresholds')
    print('Costs: historical spread is embedded in executable-side fills; extra commission/slippage = 0 (unknown, not zero in reality).')
    for symbol, (bid_name, ask_name) in ba.FILES.items():
        paired = ba.load_pair(bid_name, ask_name)
        audit = data_audit(paired)
        bid = [{'ts':x['ts'],'open':x['b_open'],'high':x['b_high'],'low':x['b_low'],'close':x['b_close']} for x in paired]
        m15 = research.indicators(bid)
        htf = {'H1':research.aggregate(bid,60),'H4':research.aggregate(bid,240),'D1':research.aggregate(bid,1440)}
        signals = research.build_signals(m15, htf)
        filtered, blocked = apply_sr_gates(m15, signals)
        n = len(m15); a = int(n*SPLITS[0]); b = int(n*(SPLITS[0]+SPLITS[1]))
        print(f'\n[{symbol}] data={audit}')
        print(f'Raw candidate signals={len(signals)} | after S/R={len(filtered)} | blocked={dict(blocked)}')
        for label, lo, hi in (('validation',a,b),('out_of_sample',b,n)):
            print(f'  {label}:')
            for strat in ('SCALP','SWING'):
                base = metrics(ba.run_bidask(paired, signals, strat, lo, hi))
                sr = metrics(ba.run_bidask(paired, filtered, strat, lo, hi))
                print(f'    {strat} BASE={base} | SR={sr}')
    print('\nInterpretation: this is a controlled research comparison, not proof of future profitability.')
    print('The research signal generator is not identical to the full live signal_engine_v2 service.')

if __name__ == '__main__':
    run()
