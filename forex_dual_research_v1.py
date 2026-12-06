#!/usr/bin/env python3
# Research-only dual strategy backtest: M15 scalp + multi-timeframe swing.
# Uses Dukascopy M15 BID candles. Not a live trading bot.
import csv, math
from pathlib import Path
from collections import defaultdict
from bisect import bisect_right

ROOT = Path(__file__).resolve().parent / "history"
FILES = {
    "EUR/USD": ROOT / "eurusd-m15-bid-2026-09-01-2026-12-04T20-08.csv",
    "GBP/USD": ROOT / "gbpusd-m15-bid-2026-09-01-2026-12-04T20-08.csv",
}
M15 = 15 * 60 * 1000
PIP = 0.0001
COST_PIPS = 1.0  # sensitivity assumption, NOT Alpari's measured spread
SPLITS = (0.60, 0.20, 0.20)

def load(path):
    if not path.exists():
        raise FileNotFoundError(path)
    out = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        need = {"timestamp", "open", "high", "low", "close"}
        if not need.issubset(set(rd.fieldnames or [])):
            raise ValueError(f"CSV columns missing: {rd.fieldnames}")
        for x in rd:
            try:
                r = {"ts": int(float(x["timestamp"]))}
                for k in ("open", "high", "low", "close"):
                    r[k] = float(x[k])
                if (all(math.isfinite(r[k]) for k in ("open","high","low","close"))
                    and r["high"] >= max(r["open"],r["close"],r["low"])
                    and r["low"] <= min(r["open"],r["close"],r["high"])):
                    out.append(r)
            except (ValueError, TypeError):
                continue
    d = {x["ts"]: x for x in out}
    out = [d[k] for k in sorted(d)]
    if len(out) < 500:
        raise ValueError(f"Too few candles: {len(out)}")
    return out

def ema(values, n):
    z = [None] * len(values)
    if len(values) < n: return z
    p = sum(values[:n]) / n
    z[n-1] = p
    a = 2/(n+1)
    for i in range(n, len(values)):
        p = a*values[i] + (1-a)*p
        z[i] = p
    return z

def rsi(values, n=14):
    z = [None] * len(values)
    if len(values) <= n: return z
    ds = [values[i]-values[i-1] for i in range(1,n+1)]
    up = sum(max(v,0) for v in ds)/n
    dn = sum(max(-v,0) for v in ds)/n
    def val(a,b):
        if b == 0: return 100.0 if a else 50.0
        return 100 - 100/(1+a/b)
    z[n] = val(up,dn)
    for i in range(n+1,len(values)):
        d = values[i]-values[i-1]
        up = (up*(n-1)+max(d,0))/n
        dn = (dn*(n-1)+max(-d,0))/n
        z[i] = val(up,dn)
    return z

def indicators(rows):
    c = [x["close"] for x in rows]
    e20,e50 = ema(c,20),ema(c,50)
    rv = rsi(c)
    tr = []
    for i,x in enumerate(rows):
        pc = rows[i-1]["close"] if i else x["close"]
        tr.append(max(x["high"]-x["low"],abs(x["high"]-pc),abs(x["low"]-pc)))
    atr = [None]*len(rows)
    if len(rows)>14:
        p = sum(tr[1:15])/14
        atr[14] = p
        for i in range(15,len(rows)):
            p = (13*p+tr[i])/14
            atr[i] = p
    for i,x in enumerate(rows):
        x.update(e20=e20[i],e50=e50[i],rsi=rv[i],atr=atr[i])
    return rows

def aggregate(rows, minutes):
    width = minutes*60*1000
    expected = minutes//15
    groups = defaultdict(list)
    for x in rows:
        groups[(x["ts"]//width)*width].append(x)
    out = []
    for start,g in sorted(groups.items()):
        # Strict completeness: every expected M15 timestamp must exist.
        if len(g) != expected: continue
        if any(g[k]["ts"] != start+k*M15 for k in range(expected)): continue
        out.append({"ts":start,"end":start+width,"open":g[0]["open"],
                    "high":max(x["high"] for x in g),"low":min(x["low"] for x in g),
                    "close":g[-1]["close"]})
    return indicators(out)

def direction(bars, ends, t):
    j = bisect_right(ends,t)-1
    if j < 0: return "?"
    x = bars[j]
    if x["e20"] is None or x["e50"] is None: return "?"
    if x["e20"] > x["e50"] and x["close"] > x["e20"]: return "BUY"
    if x["e20"] < x["e50"] and x["close"] < x["e20"]: return "SELL"
    return "FLAT"

def build_signals(m15, htf):
    ends = {k:[x["end"] for x in v] for k,v in htf.items()}
    out = []
    for i in range(60,len(m15)-1):
        x, p = m15[i],m15[i-1]
        if any(x[k] is None for k in ("e20","e50","rsi","atr")) or x["atr"] <= 0: continue
        rng = x["high"]-x["low"]
        if not .15*x["atr"] <= rng <= 2.0*x["atr"]: continue
        recent = m15[i-5:i]
        near_buy = min(q["low"] for q in recent) <= x["e20"]+.20*x["atr"]
        near_sell = max(q["high"] for q in recent) >= x["e20"]-.20*x["atr"]
        ext = abs(x["close"]-x["e20"])/x["atr"]
        ts = x["ts"]+M15
        h1 = direction(htf["H1"],ends["H1"],ts)
        h4 = direction(htf["H4"],ends["H4"],ts)
        d1 = direction(htf["D1"],ends["D1"],ts)
        common = {"i":i,"entry_i":i+1,"atr":x["atr"],"ext":ext,
                  "h1":h1,"h4":h4,"d1":d1}
        # Scalping: M15 continuation after shallow pullback; reject stretched entries.
        buy = (x["e20"]>x["e50"] and x["close"]>x["e20"] and near_buy
               and x["close"]>p["high"] and x["close"]>x["open"]
               and 48 <= x["rsi"] <= 66 and ext <= .75 and h1=="BUY")
        sell = (x["e20"]<x["e50"] and x["close"]<x["e20"] and near_sell
                and x["close"]<p["low"] and x["close"]<x["open"]
                and 34 <= x["rsi"] <= 52 and ext <= .75 and h1=="SELL")
        if buy or sell:
            out.append(dict(common, strategy="SCALP",side="BUY" if buy else "SELL"))
        # Swing: require higher-timeframe alignment and avoid chasing extreme RSI.
        sbuy = (h1==h4==d1=="BUY" and x["e20"]>x["e50"] and x["close"]>x["e20"]
                and near_buy and x["close"]>p["high"] and 45<=x["rsi"]<=64 and ext<=1.0)
        ssell = (h1==h4==d1=="SELL" and x["e20"]<x["e50"] and x["close"]<x["e20"]
                 and near_sell and x["close"]<p["low"] and 36<=x["rsi"]<=55 and ext<=1.0)
        if sbuy or ssell:
            out.append(dict(common,strategy="SWING",side="BUY" if sbuy else "SELL"))
    return out

def run(m15, signals, strategy, start, stop):
    trades=[]
    next_free=start
    for s in signals:
        if s["strategy"] != strategy: continue
        i=s["entry_i"]
        if i < start or i >= stop or i < next_free: continue
        side=s["side"]
        entry=m15[i]["open"]
        a=s["atr"]
        if strategy=="SCALP":
            # 0.9 ATR protective stop; 1.5R target; maximum 8 M15 bars.
            dist=max(.9*a, 2.0*PIP)
            target=1.5*dist
            horizon=8
            swing_stop=None
        else:
            # Structural stop beyond the preceding 8-bar swing, with ATR buffer.
            prev=m15[max(0,s["i"]-8):s["i"]]
            if len(prev)<8: continue
            swing_stop=(min(q["low"] for q in prev)-.20*a if side=="BUY"
                        else max(q["high"] for q in prev)+.20*a)
            dist=(entry-swing_stop if side=="BUY" else swing_stop-entry)
            if dist < .65*a or dist > 2.8*a: continue
            target=2.2*dist
            horizon=48  # maximum 12 hours on M15; swing may need longer data to validate
        sl=entry-dist if side=="BUY" else entry+dist
        tp=entry+target if side=="BUY" else entry-target
        last=min(stop-1,len(m15)-1,i+horizon-1)
        if last<i: continue
        exitp=None; reason="TIME"; exit_i=last
        for j in range(i,last+1):
            b=m15[j]
            hit_sl=(b["low"]<=sl if side=="BUY" else b["high"]>=sl)
            hit_tp=(b["high"]>=tp if side=="BUY" else b["low"]<=tp)
            if hit_sl and hit_tp:
                exitp=sl; reason="SL_BOTH"; exit_i=j; break
            if hit_sl:
                exitp=sl; reason="SL"; exit_i=j; break
            if hit_tp:
                exitp=tp; reason="TP"; exit_i=j; break
        if exitp is None: exitp=m15[last]["close"]
        gross=((exitp-entry) if side=="BUY" else (entry-exitp))/PIP
        trades.append({"side":side,"gross":gross,"net":gross-COST_PIPS,
                      "reason":reason,"risk_pips":dist/PIP})
        next_free=exit_i+1
    return trades

def report(trades):
    if not trades:
        print("بدون معامله")
        return
    net=[t["net"] for t in trades]
    wins=sum(v>0 for v in net)
    total=sum(net); curve=peak=dd=0
    for v in net:
        curve+=v; peak=max(peak,curve); dd=max(dd,peak-curve)
    pf=sum(v for v in net if v>0)/abs(sum(v for v in net if v<0)) if any(v<0 for v in net) else float("inf")
    print(f"N={len(net)} | برد={wins/len(net)*100:.1f}% | خالص={total:+.1f} pip | میانگین={total/len(net):+.2f} | PF={pf:.2f} | DD={dd:.1f} pip")
    print("خروج‌ها:",", ".join(f"{r}={sum(t['reason']==r for t in trades)}" for r in ("TP","SL","SL_BOTH","TIME")))

def main():
    print("آزمایش پژوهشی دوگانه | اسکالپ M15 و سوئینگ چندتایم‌فریمی")
    print(f"هزینه فرضی رفت‌وبرگشت: {COST_PIPS} pip؛ این اسپرد واقعی بروکر نیست.")
    for symbol,path in FILES.items():
        print(f"\n========== {symbol} ==========")
        raw=load(path)
        m15=indicators(raw)
        htf={"H1":aggregate(raw,60),"H4":aggregate(raw,240),"D1":aggregate(raw,1440)}
        print(f"M15={len(m15)} | H1 کامل={len(htf['H1'])} | H4 کامل={len(htf['H4'])} | D1 کامل={len(htf['D1'])}")
        sig=build_signals(m15,htf)
        n=len(m15); a=int(n*SPLITS[0]); b=int(n*(SPLITS[0]+SPLITS[1]))
        for label,lo,hi in (("آموزش/توسعه",60,a),("اعتبارسنجی",a,b),("آزمون نهایی خارج‌نمونه",b,n)):
            print(f"\n--- {label} ---")
            for strategy in ("SCALP","SWING"):
                print(strategy, end=" | ")
                report(run(m15,sig,strategy,lo,hi))
        print("\nتوجه: داده فقط BID است؛ اسپرد/لغزش واقعی، کمیسیون و سوآپ لحاظ نشده‌اند.")
    print("\nاین برنامه فقط بک‌تست پژوهشی است و سفارش واقعی ارسال نمی‌کند.")

if __name__=="__main__":
    main()
