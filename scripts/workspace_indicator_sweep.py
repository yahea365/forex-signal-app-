#!/usr/bin/env python3
"""Second-stage isolated indicator and price-action sweep; never touches live Workspace."""
import json, statistics, hashlib
from collections import deque
from pathlib import Path
import workspace_four_family_lab as lab

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"research-artifacts"/"indicator_sweep_report.json"

def sma(v,n):
 out=[None]*len(v)
 for i in range(n-1,len(v)):out[i]=sum(v[i-n+1:i+1])/n
 return out

def std(v,n):
 out=[None]*len(v)
 for i in range(n-1,len(v)):
  m=sum(v[i-n+1:i+1])/n
  out[i]=(sum((x-m)**2 for x in v[i-n+1:i+1])/n)**.5
 return out

def macd(v,fast=12,slow=26,signal=9):
 a=lab.ema(v,fast);b=lab.ema(v,slow)
 line=[None if x is None or y is None else x-y for x,y in zip(a,b)]
 valid=[x for x in line if x is not None]
 # align EMA signal to non-null MACD segment
 sig=[None]*len(v)
 if valid:
  ss=lab.ema(valid,signal);j=0
  for i,x in enumerate(line):
   if x is not None:sig[i]=ss[j];j+=1
 return line,sig

def atr_wilder(rows,n=14):
    out=[None]*len(rows)
    if len(rows)<n:return out
    tr=[]
    for i,row in enumerate(rows):
        value=row["high"]-row["low"] if i==0 else max(
            row["high"]-row["low"],abs(row["high"]-rows[i-1]["close"]),
            abs(row["low"]-rows[i-1]["close"]))
        tr.append(value)
    current=sum(tr[:n])/n
    out[n-1]=current
    for i in range(n,len(rows)):
        current=(current*(n-1)+tr[i])/n
        out[i]=current
    return out

def rsi_wilder(values,n=14):
    out=[None]*len(values)
    if len(values)<=n:return out
    changes=[values[i]-values[i-1] for i in range(1,len(values))]
    gains=[max(0.0,x) for x in changes]
    losses=[max(0.0,-x) for x in changes]
    avg_gain=sum(gains[:n])/n;avg_loss=sum(losses[:n])/n
    def value(g,l):
        if l==0:return 100.0 if g>0 else 50.0
        return 100.0-100.0/(1.0+g/l)
    out[n]=value(avg_gain,avg_loss)
    for i in range(n+1,len(values)):
        change_index=i-1
        avg_gain=(avg_gain*(n-1)+gains[change_index])/n
        avg_loss=(avg_loss*(n-1)+losses[change_index])/n
        out[i]=value(avg_gain,avg_loss)
    return out

def directional_movement(rows,n=14):
    """Wilder +DI/-DI and ADX; all values are causal and aligned to the current bar."""
    length=len(rows)
    adx_values=[None]*length;plus_di=[None]*length;minus_di=[None]*length
    if length<=2*n:return adx_values,plus_di,minus_di
    plus=[0.0]*length;minus=[0.0]*length;tr=[0.0]*length
    for i in range(1,length):
        up=rows[i]["high"]-rows[i-1]["high"]
        down=rows[i-1]["low"]-rows[i]["low"]
        plus[i]=up if up>down and up>0 else 0.0
        minus[i]=down if down>up and down>0 else 0.0
        tr[i]=max(rows[i]["high"]-rows[i]["low"],
                  abs(rows[i]["high"]-rows[i-1]["close"]),
                  abs(rows[i]["low"]-rows[i-1]["close"]))
    def wilder_sum(values):
        smoothed=[None]*length
        current=sum(values[1:n+1])
        smoothed[n]=current
        for i in range(n+1,length):
            current=current-current/n+values[i]
            smoothed[i]=current
        return smoothed
    tr_s=wilder_sum(tr);plus_s=wilder_sum(plus);minus_s=wilder_sum(minus)
    dx=[None]*length
    for i in range(n,length):
        if tr_s[i] is None or tr_s[i]<=0:continue
        pdi=100.0*plus_s[i]/tr_s[i];mdi=100.0*minus_s[i]/tr_s[i]
        plus_di[i]=pdi;minus_di[i]=mdi
        dx[i]=100.0*abs(pdi-mdi)/(pdi+mdi) if pdi+mdi>0 else 0.0
    first=2*n-1
    initial=[x for x in dx[n:first+1] if x is not None]
    if len(initial)<n:return adx_values,plus_di,minus_di
    current=sum(initial)/n;adx_values[first]=current
    for i in range(first+1,length):
        if dx[i] is not None:
            current=(current*(n-1)+dx[i])/n
            adx_values[i]=current
    return adx_values,plus_di,minus_di

def adx(rows,n=14):
    return directional_movement(rows,n)[0]

def stochastic(rows,n=14,smooth=3,signal=3):
    """Slow stochastic (14,3,3): raw %K, 3-bar slow %K, then 3-bar %D."""
    raw=[None]*len(rows);k=[None]*len(rows);d=[None]*len(rows)
    highs=[x["high"] for x in rows];lows=[x["low"] for x in rows]
    hh=rolling_extreme(highs,n,True);ll=rolling_extreme(lows,n,False)
    for i in range(n-1,len(rows)):
        raw[i]=50.0 if hh[i]==ll[i] else 100.0*(rows[i]["close"]-ll[i])/(hh[i]-ll[i])
    for i in range(n+smooth-2,len(rows)):
        values=raw[i-smooth+1:i+1]
        if all(x is not None for x in values):k[i]=sum(values)/smooth
    for i in range(n+smooth+signal-3,len(rows)):
        values=k[i-signal+1:i+1]
        if all(x is not None for x in values):d[i]=sum(values)/signal
    return k,d

def rolling_extreme(values,period,maximum=True):
    out=[None]*len(values);queue=deque()
    for i,value in enumerate(values):
        while queue and queue[0]<=i-period:queue.popleft()
        while queue and ((values[queue[-1]]<=value) if maximum else (values[queue[-1]]>=value)):queue.pop()
        queue.append(i)
        if i>=period-1:out[i]=values[queue[0]]
    return out

def ichimoku(rows,tenkan_period=9,kijun_period=26,senkou_period=52):
    n=len(rows)
    highs=[r["high"] for r in rows];lows=[r["low"] for r in rows]
    def midline(period):
        hi=rolling_extreme(highs,period,True);lo=rolling_extreme(lows,period,False)
        return [None if h is None or l is None else (h+l)/2 for h,l in zip(hi,lo)]
    tenkan=midline(tenkan_period);kijun=midline(kijun_period);span_b=midline(senkou_period)
    span_a=[None if t is None or k is None else (t+k)/2 for t,k in zip(tenkan,kijun)]
    return tenkan,kijun,span_a,span_b

def divergence_flags(rows,oscillator,left=3,right=3,max_distance=60):
    """Return divergence only on the bar that confirms the right-hand pivot; no pivot look-ahead."""
    n=len(rows);bull=[False]*n;bear=[False]*n
    last_low=None;last_high=None
    for confirm in range(left+right,n):
        pivot=confirm-right
        if oscillator[pivot] is None:continue
        lo=pivot-left;hi=pivot+right+1
        window_lows=[rows[j]["low"] for j in range(lo,hi)]
        window_highs=[rows[j]["high"] for j in range(lo,hi)]
        is_low=rows[pivot]["low"]==min(window_lows) and window_lows.count(rows[pivot]["low"])==1
        is_high=rows[pivot]["high"]==max(window_highs) and window_highs.count(rows[pivot]["high"])==1
        if is_low:
            current=(pivot,rows[pivot]["low"],oscillator[pivot])
            if last_low and pivot-last_low[0]<=max_distance and current[1]<last_low[1] and current[2]>last_low[2]:
                bull[confirm]=True
            last_low=current
        if is_high:
            current=(pivot,rows[pivot]["high"],oscillator[pivot])
            if last_high and pivot-last_high[0]<=max_distance and current[1]>last_high[1] and current[2]<last_high[2]:
                bear[confirm]=True
            last_high=current
    return bull,bear

def signals(pairs,family,strategy,params):
 bid=[x[0] for x in pairs];ask=[x[1] for x in pairs];c=[x["close"] for x in bid]
 h=[x["high"] for x in bid];lo=[x["low"] for x in bid]
 n=len(c);sig=[0]*n;atr=atr_wilder(bid,14)
 ef=lab.ema(c,params.get("fast",9));es=lab.ema(c,params.get("slow",21));trend=lab.ema(c,params.get("trend",200))
 ema50=lab.ema(c,50);ema100=lab.ema(c,100);ema200=lab.ema(c,200)
 base150=sma(c,150);base365=sma(c,365)
 rr=rsi_wilder(c,14);ml,ms=macd(c);adxv,pdi,mdi=directional_movement(bid);sk,sd=stochastic(bid)
 mid=sma(c,20);dev=std(c,20);upper=[None if m is None or z is None else m+2*z for m,z in zip(mid,dev)];lower=[None if m is None or z is None else m-2*z for m,z in zip(mid,dev)]
 tenkan,kijun,span_a,span_b=ichimoku(bid)
 macd_hist=[None if x is None or y is None else x-y for x,y in zip(ml,ms)]
 rsi_bull,rsi_bear=divergence_flags(bid,rr)
 macd_bull,macd_bear=divergence_flags(bid,macd_hist)
 look=params.get("lookback",20);rlo=params.get("rsi_low",30);rhi=params.get("rsi_high",70)
 start_index=365 if strategy=="BASE_150_365" else 205
 for i in range(start_index,n-1):
  if atr[i] is None or atr[i]<=0 or rr[i] is None:continue
  side=0;uptrend=trend[i] is not None and c[i]>trend[i];downtrend=trend[i] is not None and c[i]<trend[i]
  if strategy=="EMA_CROSS":
   if ef[i]>es[i] and ef[i-1]<=es[i-1] and (uptrend or family=="SCALP"):side=1
   elif ef[i]<es[i] and ef[i-1]>=es[i-1] and (downtrend or family=="SCALP"):side=-1
  elif strategy=="EMA_50_100_STACK":
   if ema50[i] is not None and ema100[i] is not None and ema200[i] is not None and c[i]>ema200[i] and ema50[i]>ema100[i]>ema200[i]:side=1
   elif ema50[i] is not None and ema100[i] is not None and ema200[i] is not None and c[i]<ema200[i] and ema50[i]<ema100[i]<ema200[i]:side=-1
  elif strategy=="BASE_150_365":
   if base150[i] is not None and base365[i] is not None and c[i]>base150[i]>base365[i]:side=1
   elif base150[i] is not None and base365[i] is not None and c[i]<base150[i]<base365[i]:side=-1
  elif strategy=="EMA_PULLBACK":
   if ef[i]>es[i] and c[i]>trend[i] and lo[i]<=ef[i]+.2*atr[i] and c[i]>ef[i] and rr[i]>45:side=1
   elif ef[i]<es[i] and c[i]<trend[i] and h[i]>=ef[i]-.2*atr[i] and c[i]<ef[i] and rr[i]<55:side=-1
  elif strategy=="BB_MEAN_REVERT":
   if c[i]<=lower[i] and rr[i]<rlo and c[i]>bid[i]["open"]:side=1
   elif c[i]>=upper[i] and rr[i]>rhi and c[i]<bid[i]["open"]:side=-1
  elif strategy=="BB_SQUEEZE_BREAK":
   width=(upper[i]-lower[i])/mid[i] if mid[i] else 1
   prevwidth=(upper[i-1]-lower[i-1])/mid[i-1] if mid[i-1] else 1
   if width<params.get("squeeze",.012) and prevwidth>=width and c[i]>upper[i]:side=1
   elif width<params.get("squeeze",.012) and prevwidth>=width and c[i]<lower[i]:side=-1
  elif strategy=="MACD_TREND":
   if ml[i] is not None and ms[i] is not None and ml[i]>ms[i] and ml[i-1] is not None and ms[i-1] is not None and ml[i-1]<=ms[i-1] and uptrend and (adxv[i] or 0)>=params.get("adx_min",20):side=1
   elif ml[i] is not None and ms[i] is not None and ml[i]<ms[i] and ml[i-1] is not None and ms[i-1] is not None and ml[i-1]>=ms[i-1] and downtrend and (adxv[i] or 0)>=params.get("adx_min",20):side=-1
  elif strategy=="STOCH_TREND":
   if sk[i] is not None and sd[i] is not None and sk[i-1] is not None and sd[i-1] is not None and sk[i]>sd[i] and sk[i-1]<=sd[i-1] and sk[i]<25 and uptrend:side=1
   elif sk[i] is not None and sd[i] is not None and sk[i-1] is not None and sd[i-1] is not None and sk[i]<sd[i] and sk[i-1]>=sd[i-1] and sk[i]>75 and downtrend:side=-1
  elif strategy=="ADX_DI_TREND":
   if adxv[i] is not None and pdi[i] is not None and mdi[i] is not None and adxv[i]>=params.get("adx_min",25) and pdi[i]>mdi[i] and uptrend:side=1
   elif adxv[i] is not None and pdi[i] is not None and mdi[i] is not None and adxv[i]>=params.get("adx_min",25) and mdi[i]>pdi[i] and downtrend:side=-1
  elif strategy=="PRICE_BREAKOUT":
   hi=max(h[i-look:i]);ll=min(lo[i-look:i])
   if c[i]>hi and uptrend:side=1
   elif c[i]<ll and downtrend:side=-1
  elif strategy=="FIB_PULLBACK":
   hi=max(h[i-look:i]);ll=min(lo[i-look:i]);swing=hi-ll;f=params.get("fib",.618)
   if swing>=3*atr[i] and uptrend and lo[i]<=hi-f*swing+.15*atr[i] and c[i]>hi-f*swing and c[i]>bid[i]["open"]:side=1
   elif swing>=3*atr[i] and downtrend and h[i]>=ll+f*swing-.15*atr[i] and c[i]<ll+f*swing and c[i]<bid[i]["open"]:side=-1
  elif strategy=="RSI_REVERSAL":
   if rr[i]<=rlo and c[i]>bid[i]["open"] and c[i]>c[i-1]:side=1
   elif rr[i]>=rhi and c[i]<bid[i]["open"] and c[i]<c[i-1]:side=-1
  elif strategy=="ICHIMOKU_TREND":
   cloud_i=i-26
   if cloud_i>=0 and span_a[cloud_i] is not None and span_b[cloud_i] is not None and tenkan[i] is not None and kijun[i] is not None:
    cloud_top=max(span_a[cloud_i],span_b[cloud_i]);cloud_bottom=min(span_a[cloud_i],span_b[cloud_i])
    if c[i]>cloud_top and tenkan[i]>kijun[i] and c[i]>h[i-26]:side=1
    elif c[i]<cloud_bottom and tenkan[i]<kijun[i] and c[i]<lo[i-26]:side=-1
  elif strategy=="RSI_DIVERGENCE":
   if rsi_bull[i] and c[i]>bid[i]["open"]:side=1
   elif rsi_bear[i] and c[i]<bid[i]["open"]:side=-1
  elif strategy=="DIVERGENCE_CONFLUENCE":
   if rsi_bull[i] and macd_bull[i] and c[i]>bid[i]["open"] and c[i]>c[i-1]:side=1
   elif rsi_bear[i] and macd_bear[i] and c[i]<bid[i]["open"] and c[i]<c[i-1]:side=-1
  sig[i]=side
 return sig,atr

def run():
 report={"research_only":True,"execution_enabled":False,"stage":"indicator-price-action-sweep","strategies":[],
 "methodology":"Signals use completed bars only and are entered next bar open; Bid/Ask execution spread embedded; costs are sensitivity assumptions; same-bar SL/TP worst-case stop-first; chronological walk-forward; Ichimoku cloud is read with its 26-bar displacement; divergence pivots are emitted only after right-side confirmation; no live signal or order side effects."}
 grids={
 "SCALP":["EMA_CROSS","BB_MEAN_REVERT","BB_SQUEEZE_BREAK","STOCH_TREND","RSI_REVERSAL","RSI_DIVERGENCE","DIVERGENCE_CONFLUENCE"],
 "SWING":["EMA_PULLBACK","EMA_50_100_STACK","BASE_150_365","MACD_TREND","STOCH_TREND","ADX_DI_TREND","FIB_PULLBACK","PRICE_BREAKOUT","ICHIMOKU_TREND","DIVERGENCE_CONFLUENCE"],
 "MULTI_DAY":["EMA_50_100_STACK","BASE_150_365","MACD_TREND","ADX_DI_TREND","EMA_PULLBACK","PRICE_BREAKOUT","FIB_PULLBACK","ICHIMOKU_TREND"],
 "FUTURE_TURNING_POINT":["BB_MEAN_REVERT","RSI_REVERSAL","FIB_PULLBACK","STOCH_TREND","RSI_DIVERGENCE","DIVERGENCE_CONFLUENCE"]}
 params=[{"fast":9,"slow":21,"trend":200,"rsi_low":30,"rsi_high":70,"lookback":20,"fib":.618,"hold":4,"sl":1.2,"rr":1.5},
 {"fast":5,"slow":20,"trend":200,"rsi_low":25,"rsi_high":75,"lookback":30,"fib":.5,"hold":8,"sl":1.5,"rr":1.8},
 {"fast":12,"slow":26,"trend":150,"rsi_low":35,"rsi_high":65,"lookback":50,"fib":.382,"hold":16,"sl":1.8,"rr":2.0}]
 for sym,(bf,af,pip) in lab.PAIRS.items():
  pairs=lab.align(lab.read_csv(lab.HISTORY/bf),lab.read_csv(lab.HISTORY/af))
  for fam,strategies in grids.items():
   timeframes={"SCALP":("M15",),"SWING":("H4","D1"),"MULTI_DAY":("H4","D1"),"FUTURE_TURNING_POINT":("H1","H4")}[fam]
   for tf in timeframes:
    data=lab.resample(pairs,tf)
    for strat in strategies:
     for pi,p in enumerate(params):
      sig,aa=signals(data,fam,strat,p)
      for cost in lab.COST_CASES:
       folds=[];n=len(data);warm=int(n*.2);fold=max(1,int(n*.2))
       for fi in range(3):
        st=warm+fi*fold;en=min(n,warm+(fi+1)*fold)
        ts=lab.simulate(data,sig,aa,pip,cost,p["hold"],p["sl"],p["rr"],st,en,3.0)
        folds.append(lab.metrics(ts))
       vals=[x["expectancy_pips"] for x in folds if x["expectancy_pips"] is not None]
       report["strategies"].append({"symbol":sym,"family":fam,"timeframe":tf,"strategy":strat,"param_id":f"P{pi+1}","params":p,"cost":cost["name"],"folds":folds,"trades":sum(x["trades"] for x in folds),"mean_walk_forward_expectancy":statistics.mean(vals) if vals else None,"status":"RESEARCH_ONLY"})
 report["summary"]={"count":len(report["strategies"]),"candidate_positive_all_folds":sum(1 for x in report["strategies"] if x["trades"]>=30 and x["mean_walk_forward_expectancy"] is not None and all((f["expectancy_pips"] or 0)>0 and f["trades"]>=5 for f in x["folds"])),"holdout_used":False}
 report["limitations"]=["Available source history is M15 only; SCALP cannot be honestly tested on M1/M5. Higher bars are resampled only from complete M15 intervals.","Source provider provenance and 15.6% flat-bar rate require audit.","No verified USDJPY, DXY, news timestamps, real broker commission/slippage/swap, latency or tick-volume data.","Ichimoku and pivot-confirmed RSI/MACD divergence are exploratory hypotheses, not proven edges.","Indicator grid is exploratory and subject to multiple-testing; no operational deployment or live execution allowed."]
 payload=json.dumps(report,ensure_ascii=False,indent=2);report["sha256"]=hashlib.sha256(payload.encode()).hexdigest()
 OUT.parent.mkdir(exist_ok=True);OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps(report["summary"]|{"file":str(OUT),"sha256":report["sha256"]},indent=2))
if __name__=="__main__":run()
