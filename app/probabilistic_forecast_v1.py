"""Research-only multi-horizon probabilistic FX forecast. No trade execution."""
from __future__ import annotations
from math import erf, exp, log, sqrt
from datetime import datetime, timezone
import hashlib, random
try:
    from regime_hmm_v1 import infer_regime
except ImportError:  # package-style import
    from .regime_hmm_v1 import infer_regime

HORIZONS = {"6h":24, "24h":96, "3d":288, "7d":672, "14d":1344, "30d":2880}
MIN_BARS = 160
MODEL_VERSION = "probabilistic-forecast-v1.0"

def _clamp(x, lo, hi): return max(lo, min(hi, x))
def _returns(c): return [log(c[i]/c[i-1]) for i in range(1,len(c)) if c[i]>0 and c[i-1]>0]
def _quantile(v,q):
    if not v: return 0.0
    x=sorted(v); p=(len(x)-1)*q; a=int(p); b=min(a+1,len(x)-1)
    return x[a]+(x[b]-x[a])*(p-a)
def _ewma_vol(rs, lam=.94):
    if not rs: return 0.0
    v=sum(x*x for x in rs[:min(20,len(rs))])/min(20,len(rs))
    for x in rs: v=lam*v+(1-lam)*x*x
    return sqrt(max(v,1e-14))
def _regime_filter(rs):
    if len(rs)<60: return {"state":"UNKNOWN","probabilities":{"RANGE":None,"TREND":None,"STRESS":None}}
    recent=rs[-48:]; vol=_ewma_vol(recent); mean=sum(recent)/len(recent)
    direction=abs(mean)/max(vol,1e-12)
    baseline=rs[-min(500,len(rs)):-48] or rs[:-1]
    cutoff=_quantile([abs(x) for x in baseline],.90)
    stress=sum(abs(x)>cutoff for x in recent)/len(recent) if cutoff>0 else 0
    base_vol=_ewma_vol(rs[:-48])
    ps=_clamp(stress*1.6+(.25 if base_vol and vol>1.8*base_vol else 0),.02,.85)
    pt=_clamp((direction-.08)*1.8,.03,.85)*(1-ps)
    pr=max(.01,1-ps-pt); total=ps+pt+pr
    probs={"RANGE":pr/total,"TREND":pt/total,"STRESS":ps/total}
    return {"state":max(probs,key=probs.get),"probabilities":{k:round(v,4) for k,v in probs.items()}}
def _drift(rs):
    if len(rs)<40: return 0.0,{}
    windows={"short":rs[-24:],"medium":rs[-96:],"long":rs[-min(480,len(rs)):]}
    est={}
    for k,s in windows.items(): est[k]=(sum(s)/len(s))*(len(s)/(len(s)+160.0))
    w={"short":.45,"medium":.35,"long":.20}
    return sum(est[k]*w[k] for k in w),est
def _bounded_horizon_drift(drift, vol, steps):
    """Cap uncalibrated cumulative drift to 0.25 sigma at the selected horizon."""
    drift_cap = 0.25 * vol / sqrt(max(steps, 1))
    return _clamp(drift, -drift_cap, drift_cap)

def _bootstrap(rs,drift,vol,steps,seed,n=1000):
    rng=random.Random(seed); sample=rs[-min(1000,len(rs)):]
    if len(sample)<30:return []
    avg=sum(sample)/len(sample); centered=[x-avg for x in sample]
    scale=_clamp(vol/max(_ewma_vol(sample),1e-12),.45,2.8); out=[]
    # FX drift is notoriously unstable. Until walk-forward calibration exists,
    # cap its cumulative contribution to 0.25 sigma at every horizon. This
    # prevents tiny sample drift from compounding into 99-100% long-horizon calls.
    bounded_drift = _bounded_horizon_drift(drift, vol, steps)
    for _ in range(n):
        pos=rng.randrange(len(centered)); total=0.; left=steps
        while left:
            run=min(4,left)
            for _j in range(run):
                total+=bounded_drift+centered[pos]*scale; pos=(pos+1)%len(centered)
            left-=run
            if rng.random()<.35: pos=rng.randrange(len(centered))
        out.append(total)
    return out
def _parse_closes(snapshot,symbol):
    raw=(((snapshot.get("bars") or {}).get(symbol) or {}).get("M15"))
    if not isinstance(raw,list):return [],[]
    rows=[]
    for r in raw:
        if not isinstance(r,dict):continue
        try:
            ts=int(r.get("ts",r.get("timestamp"))); o,h,l,c=(float(r[k]) for k in ("open","high","low","close"))
            if ts<=0 or min(o,h,l,c)<=0 or h<max(o,l,c) or l>min(o,h,c):continue
            rows.append((ts,c))
        except (TypeError,ValueError,OverflowError,KeyError):continue
    dedup={ts:c for ts,c in rows}; ordered=sorted(dedup.items()); tail=[]
    for item in reversed(ordered):
        if tail:
            gap=tail[-1][0]-item[0]
            old_dt=datetime.fromtimestamp(item[0]/1000,tz=timezone.utc)
            new_dt=datetime.fromtimestamp(tail[-1][0]/1000,tz=timezone.utc)
            weekend=(old_dt.weekday()==4 and new_dt.weekday()==6 and 36*3600000<=gap<=72*3600000)
            if abs(gap-900000)>2000 and not weekend: break
        tail.append(item)
    tail.reverse()
    return [x[1] for x in tail],[x[0] for x in tail]
def forecast_symbol(snapshot,symbol):
    closes,stamps=_parse_closes(snapshot,symbol)
    if len(closes)<MIN_BARS:
        return {"symbol":symbol,"state":"WAIT","reason":"حداقل ۱۶۰ کندل پیوسته M15 لازم است.",
                "bars_used":len(closes),"horizons":{},"calibration":"NOT_CALIBRATED"}
    import time
    age_ms=int(time.time()*1000)-stamps[-1]
    if age_ms < -300000 or age_ms > 3600000:
        return {"symbol":symbol,"state":"WAIT","reason":"آخرین کندل M15 خارج از محدوده تازگی مجاز است.","bars_used":len(closes),"horizons":{},"calibration":"NOT_CALIBRATED"}
    rs=_returns(closes); heuristic_regime=_regime_filter(rs); hmm_regime=infer_regime(rs); regime=hmm_regime if hmm_regime.get("state")!="UNKNOWN" else heuristic_regime; drift,scales=_drift(rs); vol=_ewma_vol(rs); last=closes[-1]
    dxy=snapshot.get("dxy") if isinstance(snapshot.get("dxy"),dict) else {}
    news=snapshot.get("news") if isinstance(snapshot.get("news"),dict) else {}
    dxy_state=str(dxy.get("trend","UNKNOWN")).upper(); dxy_adj=0.
    if dxy_state in ("BUY","SELL") and str(dxy.get("status","")).lower() in ("ok","valid","fresh"):
        dxy_adj=(-1 if dxy_state=="BUY" else 1)*vol*.08; drift+=dxy_adj
    news_state=str(news.get("status","UNKNOWN")).upper()
    news_penalty=.10 if news_state in ("HIGH_RISK","BLOCKED") else 0.
    forecasts={}
    for label,steps in HORIZONS.items():
        seed=int(hashlib.sha256(f"{symbol}:{stamps[-1]}:{label}:{MODEL_VERSION}".encode()).hexdigest()[:8],16)
        paths=_bootstrap(rs,drift,vol,steps,seed)
        flat_band=max(vol*sqrt(steps)*0.10,1e-8)
        up=sum(x>flat_band for x in paths)/len(paths); down=sum(x< -flat_band for x in paths)/len(paths); flat=max(0.,1-up-down)
        q10,q50,q90=(_quantile(paths,q) for q in (.10,.50,.90))
        quality=_clamp((len(rs)/800)*(.85 if regime["state"]!="UNKNOWN" else .45)*(1-news_penalty),.15,.85)
        direction="NEUTRAL" if abs(up-down)<.08 else ("BULLISH" if up>down else "BEARISH")
        forecasts[label]={"direction":direction,"model_probability_up_pct":round(up*100,1),
          "model_probability_down_pct":round(down*100,1),"model_probability_flat_pct":round(flat*100,1),
          "median_price":round(last*exp(q50),6),"price_interval_80":[round(last*exp(q10),6),round(last*exp(q90),6)],
          "expected_change_pct":round((exp(sum(paths)/len(paths))-1)*100,3),
          "uncertainty_pct_1sigma":round(vol*sqrt(steps)*100,3),
          "model_quality_score":round(quality*100,1),"regime":regime["state"],"regime_method":regime.get("model","heuristic_threshold_fallback"),
          "directional_drift_cap_sigma":0.25,
          "status":"RESEARCH_ONLY_UNCALIBRATED"}
    return {"symbol":symbol,"state":"FORECAST_AVAILABLE","as_of_ms":stamps[-1],"last_close":last,
      "bars_used":len(closes),"regime":regime,"regime_method":regime.get("model","heuristic_threshold_fallback"),"heuristic_regime":heuristic_regime,"drift_components_per_m15":{k:round(v,9) for k,v in scales.items()},
      "ewma_volatility_per_m15":round(vol,9),"dxy_context":{"trend":dxy_state,"bounded_adjustment_per_m15":round(dxy_adj,9)},
      "news_context":{"status":news_state,"uncertainty_penalty":news_penalty},"horizons":forecasts,
      "calibration":"NOT_CALIBRATED","warning":"احتمال‌ها مدل‌محور و کالیبره‌نشده‌اند؛ احتمال برد معامله نیستند."}
def forecast_snapshot(snapshot):
    if not isinstance(snapshot,dict):
        return {"engine":MODEL_VERSION,"state":"WAIT","reason":"داده بازار در دسترس نیست.","symbols":{},"execution_enabled":False}
    symbols={s:forecast_symbol(snapshot,s) for s in ("EURUSD","GBPUSD")}
    ready=any(x["state"]=="FORECAST_AVAILABLE" for x in symbols.values())
    return {"engine":MODEL_VERSION,"state":"AVAILABLE" if ready else "WAIT","generated_for":["EURUSD","GBPUSD"],
      "horizons":list(HORIZONS),"symbols":symbols,
      "methodology":["multi-scale shrinkage drift","EWMA volatility","three-state diagonal Gaussian HMM regime posterior","block-bootstrap Monte Carlo","bounded DXY/news context"],
      "execution_enabled":False,"calibration":"NOT_CALIBRATED",
      "note":"خروجی پژوهشی است؛ پیش از استفاده تصمیمی به ثبت زنده، walk-forward و کالیبراسیون نیاز دارد."}
