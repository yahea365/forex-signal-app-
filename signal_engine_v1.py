#!/usr/bin/env python3
"""Conservative, closed-candle FX signal evaluator. No order execution.
Input is normalized JSON; unavailable/stale/unsafe data always yields WAIT.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
import math

TF_MS = {"M5": 300_000, "M15": 900_000, "M30": 1_800_000, "H1": 3_600_000,
         "H4": 14_400_000, "D1": 86_400_000}
PIP = {"EURUSD": 0.0001, "GBPUSD": 0.0001}
SPREAD_CAP_PIPS = {"EURUSD": 0.8, "GBPUSD": 1.2}
MIN_BARS = 60

class DataError(ValueError):
    pass

def _finite(x: Any) -> bool:
    try: return math.isfinite(float(x))
    except (TypeError, ValueError): return False

def _weekend_gap_allowed(previous_ts: int, current_ts: int, tf: str) -> bool:
    gap = current_ts - previous_ts
    if gap <= TF_MS[tf] or gap > 72 * 60 * 60_000:
        return False
    previous = datetime.fromtimestamp(previous_ts / 1000, tz=timezone.utc)
    current = datetime.fromtimestamp(current_ts / 1000, tz=timezone.utc)
    return previous.weekday() == 4 and current.weekday() in (6, 0)


def validate_bars(rows: list[dict], tf: str, now_ms: int) -> list[dict]:
    if tf not in TF_MS or not isinstance(rows, list) or len(rows) < MIN_BARS:
        raise DataError(f"{tf}: insufficient bars")
    out=[]; seen=set(); prev=None
    for raw in rows:
        try:
            ts=int(raw["ts"]); o,h,l,c=(float(raw[k]) for k in ("open","high","low","close"))
        except (KeyError, TypeError, ValueError):
            raise DataError(f"{tf}: malformed candle")
        if ts in seen or (prev is not None and ts <= prev): raise DataError(f"{tf}: duplicate or unordered timestamps")
        if not all(map(_finite,(o,h,l,c))) or h < max(o,c,l) or l > min(o,c,h): raise DataError(f"{tf}: invalid OHLC")
        # Input timestamps identify candle OPEN. Only explicitly completed bars are eligible.
        if raw.get("complete") is not True: continue
        if ts + TF_MS[tf] > now_ms: continue
        seen.add(ts); prev=ts
        out.append({"ts":ts,"open":o,"high":h,"low":l,"close":c})
    if len(out) < MIN_BARS: raise DataError(f"{tf}: fewer than {MIN_BARS} closed bars")
    # Do not fabricate missing candles. Permit only short provider no-trade gaps
    # (at most two absent intervals); larger discontinuities remain a hard WAIT.
    tail=out[-20:]
    max_gap = TF_MS[tf] * 3
    for a,b in zip(tail,tail[1:]):
        gap = b["ts"] - a["ts"]
        if gap > max_gap and not _weekend_gap_allowed(a["ts"], b["ts"], tf):
            raise DataError(f"{tf}: excessive gap in latest 20 bars ({gap // TF_MS[tf]} intervals)")
    age=now_ms-(out[-1]["ts"]+TF_MS[tf])
    if age > (3 if tf == 'D1' else 2)*TF_MS[tf]: raise DataError(f"{tf}: stale candles")
    return out

def ema(values, period):
    if len(values)<period: return [None]*len(values)
    out=[None]*len(values); v=sum(values[:period])/period; out[period-1]=v
    alpha=2/(period+1)
    for i in range(period,len(values)):
        v=alpha*values[i]+(1-alpha)*v; out[i]=v
    return out

def rsi(values, period=14):
    out=[None]*len(values)
    if len(values)<=period: return out
    gains=[max(values[i]-values[i-1],0) for i in range(1,period+1)]
    losses=[max(values[i-1]-values[i],0) for i in range(1,period+1)]
    ag=sum(gains)/period; al=sum(losses)/period
    def val(g,l): return 100.0 if l==0 and g>0 else (50.0 if l==0 else 100-100/(1+g/l))
    out[period]=val(ag,al)
    for i in range(period+1,len(values)):
        d=values[i]-values[i-1]; ag=(ag*(period-1)+max(d,0))/period; al=(al*(period-1)+max(-d,0))/period
        out[i]=val(ag,al)
    return out

def atr_adx(rows, period=14):
    n=len(rows); tr=[0.0]*n; plus=[0.0]*n; minus=[0.0]*n
    for i in range(1,n):
        cur,pr=rows[i],rows[i-1]
        tr[i]=max(cur['high']-cur['low'],abs(cur['high']-pr['close']),abs(cur['low']-pr['close']))
        up=cur['high']-pr['high']; dn=pr['low']-cur['low']
        plus[i]=up if up>dn and up>0 else 0.0
        minus[i]=dn if dn>up and dn>0 else 0.0
    atr=[None]*n; adx=[None]*n
    if n <= period*2: return atr,adx
    a=sum(tr[1:period+1])/period; p=sum(plus[1:period+1])/period; m=sum(minus[1:period+1])/period
    dxs=[]
    for i in range(period,n):
        if i>period:
            a=(a*(period-1)+tr[i])/period; p=(p*(period-1)+plus[i])/period; m=(m*(period-1)+minus[i])/period
        atr[i]=a
        pdi=100*p/a if a else 0; mdi=100*m/a if a else 0
        dx=100*abs(pdi-mdi)/(pdi+mdi) if pdi+mdi else 0
        dxs.append(dx)
        if len(dxs)==period: adx[i]=sum(dxs)/period
        elif len(dxs)>period and adx[i-1] is not None: adx[i]=(adx[i-1]*(period-1)+dx)/period
    return atr,adx

def indicators(rows):
    closes=[x['close'] for x in rows]
    e20,e50,rv=ema(closes,20),ema(closes,50),rsi(closes)
    av,dx=atr_adx(rows)
    return {"ema20":e20[-1],"ema50":e50[-1],"rsi":rv[-1],"atr":av[-1],"adx":dx[-1],"close":closes[-1],"prev_close":closes[-2]}

def trend(rows):
    x=indicators(rows)
    if None in (x['ema20'],x['ema50']): return "UNKNOWN"
    if x['ema20']>x['ema50'] and x['close']>x['ema20']: return "BUY"
    if x['ema20']<x['ema50'] and x['close']<x['ema20']: return "SELL"
    return "NEUTRAL"

def analyze(payload: dict) -> dict:
    symbol=str(payload.get('symbol','')).upper().replace('/','')
    if symbol not in PIP: return _wait("نماد پشتیبانی نمی‌شود")
    now=payload.get('now_ms'); quote=payload.get('quote',{})
    if not isinstance(now,int): return _wait("زمان مرجع معتبر نیست")
    try:
        bid=float(quote['bid']); ask=float(quote['ask']); qts=int(quote['ts'])
        if not all(map(_finite,(bid,ask))) or ask<bid or bid<=0: raise ValueError()
        if now-qts>30_000 or qts>now: return _wait("قیمت زنده کهنه یا زمان آن نامعتبر است")
    except (KeyError,TypeError,ValueError): return _wait("قیمت Bid/Ask معتبر دریافت نشده است")
    spread=(ask-bid)/PIP[symbol]
    if spread>SPREAD_CAP_PIPS[symbol]: return _wait(f"اسپرد {spread:.2f} پیپ؛ بالاتر از سقف محافظه‌کارانه")
    # External risk context is mandatory for a trade recommendation in this first safe engine.
    news=payload.get('news_status','unknown')
    dxy=payload.get('dxy_trend','unknown')
    if news!='clear': return _wait("وضعیت اخبار مهم تأیید نشده یا در محدوده ممنوعیت خبری است")
    if dxy not in ('BUY','SELL','NEUTRAL'): return _wait("تأیید جهت DXY در دسترس نیست")
    bars=payload.get('bars',{})
    mode=payload.get('mode','SCALP').upper()
    if mode not in ('SCALP','SWING'): return _wait("حالت تحلیل نامعتبر است")
    base_tf='M15' if mode=='SCALP' else 'H1'
    # Strategy direction is decided by its execution timeframe, never vetoed by
    # a higher timeframe. SCALP may trade countertrend; SWING follows H1 structure.
    required=['M15','H1','H4'] if mode=='SCALP' else ['H1','H4','D1']
    try:
        checked={tf:validate_bars(bars.get(tf),tf,now) for tf in required}
        if mode=='SCALP':
            checked['M5']=validate_bars(bars.get('M5'),'M5',now)
            # M30 is an optional context layer; it never vetoes a valid M15 scalp.
            if bars.get('M30') is not None:
                checked['M30']=validate_bars(bars.get('M30'),'M30',now)
    except (DataError,TypeError) as e: return _wait(f"کیفیت/تازگی داده کافی نیست: {e}")
    x=indicators(checked[base_tf]); atr=x['atr']
    if None in (x['ema20'],x['ema50'],x['rsi'],atr,x['adx']) or atr<=0: return _wait("اندیکاتورهای کافی محاسبه نشدند")
    trends={tf:trend(checked[tf]) for tf in required if tf!=base_tf}
    if mode=='SCALP' and 'M30' in checked:
        trends['M30']=trend(checked['M30'])
    side=trend(checked[base_tf])
    if side not in ('BUY','SELL'): return _wait("جهت تایم‌فریم اجرایی هنوز مشخص نیست")
    if mode=='SWING' and (trends.get('H4') != side or trends.get('D1') != side):
        return _wait("سوئینگ فقط وقتی مجاز است که جهت اصلی H4، ماشه ورود H1 و تأیید D1 هم‌سو باشند")
    if mode=='SCALP':
        m5_direction=trend(checked['M5'])
        trends['M5']=m5_direction
        # M5 is diagnostic only; a still-running micro-pullback must not veto an M15 setup.
    # DXY is retained as a risk/context input. Its inverse relation to EURUSD/GBPUSD
    # is descriptive, not a universal direction veto for short-lived countertrend setups.
    dxy_conflict = dxy in ('BUY','SELL') and dxy==side
    trends['DXY_CONFLICT'] = 'YES' if dxy_conflict else 'NO'
    base=checked[base_tf]; last=base[-1]; recent=base[-7:-1]
    # A valid pullback may react to EMA20 or EMA50, then reclaim the
    # previous candle extreme on a completed candle.
    ema20_series=ema([b['close'] for b in base],20)
    ema50_series=ema([b['close'] for b in base],50)
    ema20_levels=[v for v in ema20_series[-7:-1] if v is not None]
    ema50_levels=[v for v in ema50_series[-7:-1] if v is not None]
    touched_buy_ema20=bool(ema20_levels) and min(b['low'] for b in recent)<=max(ema20_levels)+0.25*atr
    touched_buy_ema50=bool(ema50_levels) and min(b['low'] for b in recent)<=max(ema50_levels)+0.25*atr
    touched_sell_ema20=bool(ema20_levels) and max(b['high'] for b in recent)>=min(ema20_levels)-0.25*atr
    touched_sell_ema50=bool(ema50_levels) and max(b['high'] for b in recent)>=min(ema50_levels)-0.25*atr
    touched_buy=touched_buy_ema20 or touched_buy_ema50
    touched_sell=touched_sell_ema20 or touched_sell_ema50
    bullish_reclaim=last['close']>last['open'] and last['close']>base[-2]['high']
    bearish_reclaim=last['close']<last['open'] and last['close']<base[-2]['low']
    # A softer scalp confirmation is accepted only when M5 agrees and the
    # completed M15 candle reclaims EMA20; the strict prior-high/low break remains preferred.
    bullish_soft=(mode=='SCALP' and last['close']>last['open'] and last['close']>base[-2]['close'] and last['close']>x['ema20'] and trends.get('M5')=='BUY')
    bearish_soft=(mode=='SCALP' and last['close']<last['open'] and last['close']<base[-2]['close'] and last['close']<x['ema20'] and trends.get('M5')=='SELL')
    buy_confirmed=bullish_reclaim or bullish_soft
    sell_confirmed=bearish_reclaim or bearish_soft
    extension=abs(x['close']-x['ema20'])/atr
    extension_limit=1.80 if mode=='SCALP' else 1.65
    adx_floor=8 if mode=='SCALP' else 10
    if extension>extension_limit: return _wait(f"ورود دیرهنگام: قیمت بیش از {extension_limit:.2f} ATR از EMA20 فاصله دارد")
    if x['adx']<adx_floor: return _wait(f"بازار فاقد حداقل حرکت جهت‌دار است (ADX کمتر از {adx_floor})")
    if side=='BUY':
        rsi_ok=(38<=x['rsi']<=75) if mode=='SCALP' else (40<=x['rsi']<=72)
        if not (x['ema20']>x['ema50'] and touched_buy and buy_confirmed and rsi_ok): return _wait("الگوی خرید کامل نیست: روند/پولبک/تأیید کندل و M5/RSI")
    else:
        rsi_ok=(25<=x['rsi']<=62) if mode=='SCALP' else (28<=x['rsi']<=60)
        if not (x['ema20']<x['ema50'] and touched_sell and sell_confirmed and rsi_ok): return _wait("الگوی فروش کامل نیست: روند/پولبک/تأیید کندل و M5/RSI")
    # Conservative entry at executable side of quote; stop and targets are ATR-based.
    entry=ask if side=='BUY' else bid
    sl_dist=1.5*atr
    sl=entry-sl_dist if side=='BUY' else entry+sl_dist
    targets=[entry+(side_sign*sl_dist*r) for r in (1,2,3) for side_sign in ([1] if side=='BUY' else [-1])]
    score=70 + (8 if x['adx']>=25 else 0) + (5 if abs(x['rsi']-50)>=5 else 0) + (5 if dxy in ('BUY','SELL') else 0)
    score=min(score,88)
    if score<70: return _wait("امتیاز فنی به حداقل پایه 70 نرسید")
    return {"status":"SIGNAL","symbol":symbol,"mode":mode,"side":side,"entry":round(entry,5),"stop_loss":round(sl,5),
            "take_profits":[round(v,5) for v in targets],"score":score,"spread_pips":round(spread,2),
            "reasons":["جهت از تایم‌فریم اجرایی استخراج شد؛ تایم‌فریم بالاتر فقط زمینه روند است","پولبک EMA20/EMA50 با تأیید کندل بسته‌شده؛ اسکالپ در صورت هم‌جهتی M5 از تأیید نرم‌تر هم استفاده می‌کند","عدم ورود با فاصله بیش از 1.65 ATR","اخبار و DXY به‌عنوان زمینه ریسک بررسی شدند"],
            "warnings":["فقط کندل بسته‌شده استفاده شده است","این موتور هنوز باید با داده زنده و هزینه واقعی بروکر اعتبارسنجی شود"] + (["M5 با جهت M15 متفاوت است؛ این اختلاف فقط هشدار زمان‌بندی است"] if mode=='SCALP' and trends.get('M5') in ('BUY','SELL') and trends.get('M5')!=side else []),
            "trends":trends,"context":{"higher_timeframe_countertrend": any(v in ("BUY","SELL") and v!=side for v in trends.values() if v not in ("DXY_CONFLICT",)), "dxy_conflict": dxy_conflict, "m5_conflict": mode=='SCALP' and trends.get('M5') in ('BUY','SELL') and trends.get('M5')!=side, "pullback":{"ema20": touched_buy_ema20 if side=='BUY' else touched_sell_ema20, "ema50": touched_buy_ema50 if side=='BUY' else touched_sell_ema50, "confirmed_candle": bullish_reclaim if side=='BUY' else bearish_reclaim}, "session": "EUROPE" if 6 <= datetime.fromtimestamp(now/1000,tz=timezone.utc).hour < 16 else "OTHER"},"indicators":{"RSI":round(x['rsi'],2),"ADX":round(x['adx'],2),"ATR":round(atr,6)}}

def _wait(reason):
    return {"status":"WAIT","message":"فعلاً وارد معامله نشو","reason":reason}

if __name__=='__main__':
    import json,sys
    payload=json.load(sys.stdin)
    print(json.dumps(analyze(payload),ensure_ascii=False,indent=2))
