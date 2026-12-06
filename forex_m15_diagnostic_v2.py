import csv
import math
#!/usr/bin/env python3
# Diagnostic backtest: separates BUY/SELL performance and entry conditions.
# Uses the same Dukascopy M15 BID CSV files and assumptions as the previous test.
import csv, math
from pathlib import Path
from datetime import datetime, timezone
from bisect import bisect_right
from collections import defaultdict

ROOT = Path(__file__).resolve().parent / "history"
FILES = {
    "EUR/USD": ROOT / "eurusd-m15-bid-2026-09-01-2026-12-04T20-08.csv",
    "GBP/USD": ROOT / "gbpusd-m15-bid-2026-09-01-2026-12-04T20-08.csv",
}
M15_MS = 15 * 60 * 1000
PIP = 0.0001
HORIZONS = (4, 8, 12)
STOP_ATR, TARGET_ATR = 1.0, 1.5
REPORT_COST = 1.0  # sensitivity only; replace with measured round-trip broker costs

def load_csv(path):
    if not path.exists():
        raise FileNotFoundError(f"فایل پیدا نشد: {path}")
    rows = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"timestamp", "open", "high", "low", "close"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError(f"ستون‌های CSV معتبر نیستند: {reader.fieldnames}")
        for x in reader:
            try:
                r = {"ts": int(float(x["timestamp"]))}
                for k in ("open", "high", "low", "close"):
                    r[k] = float(x[k])
                if r["high"] >= r["low"] and all(math.isfinite(r[k]) for k in ("open","high","low","close")):
                    rows.append(r)
            except (TypeError, ValueError):
                pass
    dedup = {r["ts"]: r for r in rows}
    rows = [dedup[k] for k in sorted(dedup)]
    if len(rows) < 300:
        raise ValueError(f"تعداد کندل‌ها غیرعادی کم است: {len(rows)}")
    return rows

def ema(v, n):
    out = [None] * len(v)
    if len(v) < n: return out
    p = sum(v[:n]) / n
    out[n-1] = p
    a = 2.0 / (n + 1)
    for i in range(n, len(v)):
        p = a*v[i] + (1-a)*p
        out[i] = p
    return out

def rsi(v, n=14):
    out = [None] * len(v)
    if len(v) <= n: return out
    ds = [v[i]-v[i-1] for i in range(1,n+1)]
    ag = sum(max(d,0) for d in ds)/n
    al = sum(max(-d,0) for d in ds)/n
    def calc(g,l):
        if l == 0: return 100.0 if g > 0 else 50.0
        return 100.0 - 100.0/(1.0+g/l)
    out[n] = calc(ag,al)
    for i in range(n+1,len(v)):
        d=v[i]-v[i-1]
        ag=((n-1)*ag+max(d,0))/n
        al=((n-1)*al+max(-d,0))/n
        out[i]=calc(ag,al)
    return out

def add_indicators(rows):
    v=[r["close"] for r in rows]
    e20,e50,rv=ema(v,20),ema(v,50),rsi(v)
    av=[None]*len(rows)
    tr=[]
    for i,r in enumerate(rows):
        if i==0: tr.append(r["high"]-r["low"])
        else:
            pc=rows[i-1]["close"]
            tr.append(max(r["high"]-r["low"],abs(r["high"]-pc),abs(r["low"]-pc)))
    if len(rows)>14:
        p=sum(tr[1:15])/14
        av[14]=p
        for i in range(15,len(rows)):
            p=(13*p+tr[i])/14
            av[i]=p
    for i,r in enumerate(rows):
        r.update(ema20=e20[i],ema50=e50[i],rsi=rv[i],atr=av[i])
    return rows

def aggregate(rows, minutes):
    width=minutes*60*1000
    expected=minutes//15
    groups=defaultdict(list)
    for r in rows: groups[(r["ts"]//width)*width].append(r)
    out=[]
    for bucket,g in sorted(groups.items()):
        if len(g)<math.ceil(expected*.75) or g[0]["ts"]!=bucket or g[-1]["ts"]!=bucket+width-M15_MS:
            continue
        out.append({"ts":bucket,"end":bucket+width,"open":g[0]["open"],
                    "high":max(x["high"] for x in g),"low":min(x["low"] for x in g),
                    "close":g[-1]["close"]})
    return add_indicators(out)

def trend_at(bars, ends, t):
    j=bisect_right(ends,t)-1
    if j<0: return "UNKNOWN"
    x=bars[j]
    if x["ema20"] is None or x["ema50"] is None: return "UNKNOWN"
    if x["ema20"]>x["ema50"] and x["close"]>x["ema20"]: return "BUY"
    if x["ema20"]<x["ema50"] and x["close"]<x["ema20"]: return "SELL"
    return "NEUTRAL"

def make_candidates(m15, htf):
    ends={tf:[x["end"] for x in b] for tf,b in htf.items()}
    out=[]
    for i,c in enumerate(m15):
        if i<60 or any(c[k] is None for k in ("ema20","ema50","rsi","atr")) or c["atr"]<=0: continue
        prev=m15[i-1]
        recent=m15[i-4:i]
        rng=c["high"]-c["low"]
        if not (.20*c["atr"]<=rng<=1.80*c["atr"]): continue
        touch_buy=min(x["low"] for x in recent)<=c["ema20"]+.25*c["atr"]
        touch_sell=max(x["high"] for x in recent)>=c["ema20"]-.25*c["atr"]
        buy=(c["ema20"]>c["ema50"] and c["close"]>c["ema20"] and touch_buy
             and c["close"]>prev["high"] and c["close"]>c["open"] and 50<=c["rsi"]<=70)
        sell=(c["ema20"]<c["ema50"] and c["close"]<c["ema20"] and touch_sell
              and c["close"]<prev["low"] and c["close"]<c["open"] and 30<=c["rsi"]<=50)
        if not (buy or sell) or i+1>=len(m15): continue
        side="BUY" if buy else "SELL"
        ts=c["ts"]+M15_MS
        out.append({"signal_i":i,"entry_i":i+1,"side":side,"atr":c["atr"],
                    "signal_ts":c["ts"],"entry":m15[i+1]["open"],"rsi":c["rsi"],
                    "extension":abs(c["close"]-c["ema20"])/c["atr"],
                    "H1":trend_at(htf["H1"],ends["H1"],ts),
                    "H4":trend_at(htf["H4"],ends["H4"],ts),
                    "D1":trend_at(htf["D1"],ends["D1"],ts)})
    return out

def permitted(s,mode):
    if mode=="M15": return True
    if mode=="H1H4": return s["H1"]==s["side"] and s["H4"]==s["side"]
    return s["H1"]==s["side"] and s["H4"]==s["side"] and s["D1"]==s["side"]

def simulate(m15,candidates,mode,horizon):
    trades=[]
    next_free=0
    for s in candidates:
        if s["entry_i"]<next_free or not permitted(s,mode): continue
        ei=s["entry_i"]; last=min(len(m15)-1,ei+horizon-1)
        entry=s["entry"]; sl_dist=STOP_ATR*s["atr"]; tp_dist=TARGET_ATR*s["atr"]
        if s["side"]=="BUY": sl,tp=entry-sl_dist,entry+tp_dist
        else: sl,tp=entry+sl_dist,entry-tp_dist
        exitp=None; exit_i=last; reason="TIME"
        for j in range(ei,last+1):
            b=m15[j]
            if s["side"]=="BUY": sh=b["low"]<=sl; th=b["high"]>=tp
            else: sh=b["high"]>=sl; th=b["low"]<=tp
            if sh and th: exitp=sl; exit_i=j; reason="SL_BOTH"; break
            if sh: exitp=sl; exit_i=j; reason="SL"; break
            if th: exitp=tp; exit_i=j; reason="TP"; break
        if exitp is None: exitp=m15[last]["close"]
        gross=((exitp-entry) if s["side"]=="BUY" else (entry-exitp))/PIP
        t=dict(s); t.update(gross=gross,exit_i=exit_i,reason=reason)
        trades.append(t); next_free=exit_i+1
    return trades

def stats(trades):
    if not trades: return "بدون معامله"
    net=[t["gross"]-REPORT_COST for t in trades]
    wins=sum(x>0 for x in net); losses=sum(x<0 for x in net)
    total=sum(net); curve=peak=dd=0
    for x in net:
        curve+=x; peak=max(peak,curve); dd=max(dd,peak-curve)
    return f"N={len(net)} | برد={wins} باخت={losses} | برد%={wins/len(net)*100:.1f} | خالص پس از هزینه فرضی 1 پیپ={total:+.1f} | میانگین={total/len(net):+.2f} | DD={dd:.1f}"

def main():
    print("گزارش تشخیصی تفکیک خرید/فروش و شرایط ورود")
    print("همان قواعد بک‌تست قبلی؛ فقط هزینه فرضی 1 پیپ برای مقایسه گزارش می‌شود.")
    print("این 1 پیپ اسپرد واقعی آلپاری نیست.")
    for symbol,path in FILES.items():
        print(f"\n========== {symbol} ==========")
        try:
            raw=load_csv(path); m15=add_indicators(raw)
            htf={"H1":aggregate(raw,60),"H4":aggregate(raw,240),"D1":aggregate(raw,1440)}
            cand=make_candidates(m15,htf)
            print(f"کندل‌ها={len(m15)} | سیگنال‌های اولیه={len(cand)} | خرید={sum(x['side']=='BUY' for x in cand)} | فروش={sum(x['side']=='SELL' for x in cand)}")
            for mode,label in (("M15","فقط M15"),("H1H4","تأیید H1+H4"),("H1H4D1","تأیید H1+H4+D1")):
                print(f"\n--- {label} ---")
                for horizon in HORIZONS:
                    ts=simulate(m15,cand,mode,horizon)
                    buys=[x for x in ts if x["side"]=="BUY"]
                    sells=[x for x in ts if x["side"]=="SELL"]
                    print(f"{horizon*15} دقیقه | کل: {stats(ts)}")
                    print(f"  خرید: {stats(buys)}")
                    print(f"  فروش: {stats(sells)}")
            # Entry-quality buckets on the broad M15-only, 1h sample.
            sample=simulate(m15,cand,"M15",4)
            print("\n--- تشخیص کیفیت نقطه ورود (M15، افق 1 ساعت) ---")
            for title,fn in (
                ("RSI 30-40",lambda x:30<=x["rsi"]<40),
                ("RSI 40-50",lambda x:40<=x["rsi"]<50),
                ("RSI 50-60",lambda x:50<=x["rsi"]<60),
                ("RSI 60-70",lambda x:60<=x["rsi"]<=70),
                ("فاصله EMA20 کمتر از 0.25 ATR",lambda x:x["extension"]<.25),
                ("فاصله EMA20 بین 0.25 تا 0.75 ATR",lambda x:.25<=x["extension"]<.75),
                ("فاصله EMA20 بین 0.75 تا 1.25 ATR",lambda x:.75<=x["extension"]<1.25),
                ("فاصله EMA20 بیش از 1.25 ATR",lambda x:x["extension"]>=1.25),
            ):
                group=[x for x in sample if fn(x)]
                print(f"{title}: {stats(group)}")
            print("\n--- خروج‌ها ---")
            for reason in ("TP","SL","SL_BOTH","TIME"):
                g=[x for x in sample if x["reason"]==reason]
                print(f"{reason}: {len(g)} معامله")
        except Exception as e:
            print("خطا:",repr(e))
    print("\nپایان گزارش. نتایج گذشته تضمین آینده نیستند؛ پیش از هر استفاده واقعی باید داده Bid/Ask، اسپرد، لغزش و آزمون خارج از نمونه بررسی شود.")

if __name__=="__main__":
    main()
