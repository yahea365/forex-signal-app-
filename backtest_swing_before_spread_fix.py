import csv, glob, os
from bisect import bisect_right
from datetime import datetime, timezone

START = int(datetime(2026, 9, 1, tzinfo=timezone.utc).timestamp()*1000)
NOW = int(datetime.now(timezone.utc).timestamp()*1000)

SPREAD = {"eurusd": 0.00010, "gbpusd": 0.00012}

def latest(pattern):
    files = glob.glob("history/" + pattern)
    if not files:
        raise FileNotFoundError(pattern)
    return max(files, key=os.path.getmtime)

def read_file(path):
    result = {}
    with open(path) as f:
        for r in csv.DictReader(f):
            t = int(r["timestamp"])
            result[t] = {
                "t": t,
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"])
            }
    return [result[t] for t in sorted(result)]

def ema(v, period):
    if len(v) < period:
        return None
    a = 2/(period+1)
    x = sum(v[:period])/period
    for z in v[period:]:
        x = a*z+(1-a)*x
    return x

def rsi(v, period=14):
    if len(v) < period+1:
        return None
    changes = [v[i]-v[i-1] for i in range(1,len(v))]
    gains = [max(x,0) for x in changes]
    losses = [max(-x,0) for x in changes]
    g = sum(gains[:period])/period
    l = sum(losses[:period])/period
    for i in range(period,len(gains)):
        g = (g*(period-1)+gains[i])/period
        l = (l*(period-1)+losses[i])/period
    return 100 if l == 0 else 100-100/(1+g/l)

def atr(c, period=14):
    if len(c) < period+1:
        return None
    tr = []
    for i in range(1,len(c)):
        p = c[i-1]["close"]
        x = c[i]
        tr.append(max(x["high"]-x["low"],
                      abs(x["high"]-p),abs(x["low"]-p)))
    return sum(tr[-period:])/period

def trend(c):
    v = [x["close"] for x in c]
    a,b = ema(v,20),ema(v,50)
    if a is None or b is None:
        return "NEUTRAL"
    return "BULL" if a>b else "BEAR" if a<b else "NEUTRAL"

def signal(c, ta, td, mid, spread):
    v = [x["close"] for x in c]
    fast, middle, slow = ema(v,20),ema(v,50),ema(v,200)
    rv,av = rsi(v),atr(c)

    if any(x is None for x in (fast,middle,slow,rv,av)):
        return None

    last,prev = c[-1],c[-2]
    recent = c[-8:-1]

    if len(recent)<6 or av<=0:
        return None

    cr = last["high"]-last["low"]
    if cr>2.2*av or cr<0.20*av:
        return None

    long_ok = fast>middle>slow
    short_ok = fast<middle<slow

    aligned_long = ta=="BULL" and td=="BULL"
    aligned_short = ta=="BEAR" and td=="BEAR"

    touched_long = min(x["low"] for x in recent[-3:])<=fast+0.25*av
    touched_short = max(x["high"] for x in recent[-3:])>=fast-0.25*av

    bull = last["close"]>fast and last["close"]>prev["high"] and last["close"]>last["open"]
    bear = last["close"]<fast and last["close"]<prev["low"] and last["close"]<last["open"]

    side = None
    if long_ok and aligned_long and touched_long and bull and 50<=rv<=68:
        side="BUY"
    elif short_ok and aligned_short and touched_short and bear and 32<=rv<=50:
        side="SELL"

    if side is None:
        return None

    # Entry at next candle open; spread is an explicit assumption.
    entry = mid+spread/2 if side=="BUY" else mid-spread/2

    if abs(mid-last["close"])>0.75*av:
        return None

    if side=="BUY":
        structure=entry-min(x["low"] for x in recent)
        dist=max(1.35*av,structure+0.15*av)
        if dist>2.5*av:
            return None
        sl=entry-dist
        tp=entry+1.5*dist
    else:
        structure=max(x["high"] for x in recent)-entry
        dist=max(1.35*av,structure+0.15*av)
        if dist>2.5*av:
            return None
        sl=entry+dist
        tp=entry-1.5*dist

    return side,entry,sl,tp,dist

def run(symbol):
    h1=read_file(latest(symbol+"-h1-bid-*.csv"))
    h4=read_file(latest(symbol+"-h4-bid-*.csv"))

    d1=[]
    for f in glob.glob("history/"+symbol+"-d1-bid-*.csv"):
        d1.extend(read_file(f))
    d1=sorted({x["t"]:x for x in d1}.values(),key=lambda x:x["t"])

    # Exclude incomplete candles.
    h1=[x for x in h1 if x["t"]+3600000<=NOW]
    h4=[x for x in h4 if x["t"]+14400000<=NOW]
    d1=[x for x in d1 if x["t"]+86400000<=NOW]

    h1=[x for x in h1 if x["t"]>=START]
    h4=[x for x in h4 if x["t"]>=START]
    d1=[x for x in d1 if x["t"]>=START-200*86400000]

    h4close=[x["t"]+14400000 for x in h4]
    d1close=[x["t"]+86400000 for x in d1]

    spread=SPREAD[symbol]
    trades=[]
    i=200

    while i<len(h1)-1:
        c=h1[:i+1]
        signal_time=h1[i]["t"]+3600000

        n4=bisect_right(h4close,signal_time)
        nd=bisect_right(d1close,signal_time)

        if n4<50 or nd<50:
            i+=1
            continue

        ta=trend(h4[:n4])
        td=trend(d1[:nd])
        nextbar=h1[i+1]

        s=signal(c,ta,td,nextbar["open"],spread)
        if s is None:
            i+=1
            continue

        side,entry,sl,tp,dist=s
        outcome=None
        exit_price=None
        exit_i=None

        for j in range(i+1,len(h1)):
            b=h1[j]

            if side=="BUY":
                hit_sl=b["low"]<=sl
                hit_tp=b["high"]>=tp
            else:
                hit_sl=b["high"]+spread>=sl
                hit_tp=b["low"]+spread<=tp

            # Conservative rule if both levels touched in one candle.
            if hit_sl:
                outcome="LOSS"
                exit_price=sl
                exit_i=j
                break
            if hit_tp:
                outcome="WIN"
                exit_price=tp
                exit_i=j
                break

        if outcome is None:
            trades.append({"side":side,"outcome":"OPEN","r":0})
            break

        pnl=(exit_price-entry) if side=="BUY" else (entry-exit_price)
        r=pnl/dist
        trades.append({"side":side,"outcome":outcome,"r":r})
        i=exit_i+1

    closed=[x for x in trades if x["outcome"]!="OPEN"]
    wins=sum(x["outcome"]=="WIN" for x in closed)
    losses=len(closed)-wins
    total=sum(x["r"] for x in closed)

    equity=peak=dd=0
    streak=maximum=0
    for x in closed:
        equity+=x["r"]
        peak=max(peak,equity)
        dd=max(dd,peak-equity)
        streak=streak+1 if x["r"]<0 else 0
        maximum=max(maximum,streak)

    print("\n"+"="*42)
    print("PAIR:",symbol.upper())
    print("H1 candles:",len(h1))
    print("H4 candles:",len(h4))
    print("D1 candles:",len(d1))
    print("CLOSED TRADES:",len(closed))
    print("OPEN TRADES:",len(trades)-len(closed))
    print("WINS:",wins)
    print("LOSSES:",losses)
    print("WIN RATE:",round(100*wins/len(closed),2) if closed else 0,"%")
    print("NET RESULT:",round(total,2),"R")
    print("MAX DRAWDOWN:",round(dd,2),"R")
    print("MAX CONSECUTIVE LOSSES:",maximum)

for pair in ("eurusd","gbpusd"):
    try:
        run(pair)
    except Exception as e:
        print("\nERROR",pair,repr(e))
