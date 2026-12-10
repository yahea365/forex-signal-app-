"""Post-announcement jump, OU retracement and Hawkes/CUSUM continuation research."""
from __future__ import annotations
import math
import numpy as np
import pandas as pd

class NewsSpikeModel:
    def __init__(self, cfg: dict):
        self.cfg=cfg
        self.pip=float(cfg.get("pip_size",0.0001))

    @staticmethod
    def _atr(df: pd.DataFrame, period: int=14) -> pd.Series:
        high=pd.to_numeric(df.high,errors="coerce")
        low=pd.to_numeric(df.low,errors="coerce")
        close=pd.to_numeric(df.close,errors="coerce")
        prev=close.shift(1)
        tr=pd.concat([high-low,(high-prev).abs(),(low-prev).abs()],axis=1).max(axis=1)
        return tr.rolling(period,min_periods=max(5,period//2)).mean()

    @staticmethod
    def merton_jump_posterior(pre_event_returns: np.ndarray,
                              candidate_return: float) -> dict:
        """Empirical Merton jump-diffusion mixture posterior.

        Fits a robust diffusion scale and empirical Poisson jump intensity from
        pre-release returns, then compares k=0,1,2,3 jump components for the
        post-release return. No post-release observation enters the fit.
        """
        values=np.asarray(pre_event_returns,dtype=float)
        values=values[np.isfinite(values)]
        if len(values)<20:
            return {"state":"INSUFFICIENT_PRE_EVENT_RETURNS","posterior_jump":None,
                    "pre_event_samples":int(len(values))}
        drift=float(np.median(values))
        mad=float(np.median(np.abs(values-drift)))
        sigma=1.4826*mad
        if not np.isfinite(sigma) or sigma<1e-10:
            sigma=float(np.std(values,ddof=1))
        sigma=max(sigma,1e-8)
        standardized=np.abs(values-drift)/sigma
        tail=values[standardized>=3.0]-drift
        intensity=float(np.clip((len(tail)+0.25)/(len(values)+25.0),0.001,0.20))
        if len(tail)>=2:
            jump_mean=float(np.median(tail))
            jump_mad=float(np.median(np.abs(tail-jump_mean)))
            jump_sigma=max(1.4826*jump_mad,1.25*sigma)
        elif len(tail)==1:
            jump_mean=float(tail[0])
            jump_sigma=2.0*sigma
        else:
            jump_mean=0.0
            jump_sigma=2.5*sigma
        candidate=float(candidate_return)
        log_components=[]
        for k in range(4):
            log_weight=-intensity+k*math.log(intensity)-math.lgamma(k+1)
            mean=drift+k*jump_mean
            variance=sigma*sigma+k*jump_sigma*jump_sigma
            sd=math.sqrt(max(variance,1e-16))
            log_pdf=-0.5*math.log(2.0*math.pi)-math.log(sd)-0.5*((candidate-mean)/sd)**2
            log_components.append(log_weight+log_pdf)
        peak=max(log_components)
        log_total=peak+math.log(sum(math.exp(x-peak) for x in log_components))
        jump_peak=max(log_components[1:])
        log_jump=jump_peak+math.log(sum(math.exp(x-jump_peak) for x in log_components[1:]))
        posterior=float(np.clip(math.exp(log_jump-log_total),0.0,1.0))
        return {"state":"READY","posterior_jump":posterior,
                "jump_intensity_per_bar":intensity,"diffusion_sigma":sigma,
                "jump_mean":jump_mean,"jump_sigma":jump_sigma,
                "candidate_zscore":(candidate-drift)/sigma,
                "pre_event_samples":int(len(values)),
                "mixture_components":4,"estimator":"ROBUST_EMPIRICAL_MERTON_POISSON_GAUSSIAN"}

    def detect_spike(self, df_m5: pd.DataFrame, atr_mult: float=2.0,
                     max_bars: int=12, event_ts_ms: int|None=None) -> dict:
        if df_m5 is None or len(df_m5)<22:
            return {"detected":False,"reason":"INSUFFICIENT_M5_HISTORY"}
        df=df_m5.copy()
        close=pd.to_numeric(df["close"],errors="coerce")
        atrs=pd.to_numeric(df["atr"],errors="coerce") if "atr" in df else self._atr(df)
        event_cutoff=float(event_ts_ms) if event_ts_ms is not None else None
        if event_cutoff is not None and event_cutoff<10_000_000_000:event_cutoff*=1000
        merton_unavailable=False
        for offset in range(1,min(max(1,int(max_bars)),len(df)-1)+1):
            index=len(df)-offset
            row=df.iloc[index]
            if event_cutoff is not None:
                try:
                    ts=float(row["ts"])
                    if ts<10_000_000_000:ts*=1000
                    if ts<event_cutoff:continue
                except (KeyError,TypeError,ValueError,OverflowError):
                    continue
            if index<21:continue
            previous=float(close.iloc[index-1])
            post=float(close.iloc[index])
            if not np.isfinite(previous) or not np.isfinite(post) or previous<=0 or post<=0:continue
            pre_returns=np.diff(np.log(close.iloc[:index].to_numpy(dtype=float)))
            candidate_return=math.log(post/previous)
            merton=self.merton_jump_posterior(pre_returns,candidate_return)
            if merton.get("state")!="READY":
                merton_unavailable=True
                continue
            # Use ATR known before the event candle; never let the spike inflate its own threshold.
            atr=float(atrs.iloc[index-1]) if pd.notna(atrs.iloc[index-1]) else 0.0
            spike=post-previous
            ratio=abs(spike)/atr if atr>0 else 0.0
            posterior=float(merton["posterior_jump"])
            min_posterior=float(self.cfg.get("merton_posterior_threshold",0.55))
            min_z=float(self.cfg.get("merton_min_abs_zscore",2.5))
            if (atr>0 and ratio>=atr_mult and posterior>=min_posterior
                    and abs(float(merton["candidate_zscore"]))>=min_z):
                return {"detected":True,"model":"MERTON_JUMP_DIFFUSION",
                        "candles_ago":offset,"direction":"UP" if spike>0 else "DOWN",
                        "spike_size":spike,"spike_pips":abs(spike)/self.pip,
                        "pre_price":previous,"post_price":post,
                        "spike_high":float(row.high),"spike_low":float(row.low),
                        "atr_m5":atr,"spike_atr_ratio":ratio,
                        "merton":merton,"merton_jump_probability":posterior,
                        "merton_threshold":min_posterior,
                        "bar_ts":int(row.ts) if "ts" in row and pd.notna(row.ts) else None,
                        "event_ts_ms":event_ts_ms}
        reason="MERTON_INSUFFICIENT_PRE_EVENT_RETURNS" if merton_unavailable else "NO_POST_EVENT_MERTON_JUMP"
        return {"detected":False,"reason":reason,"model":"MERTON_JUMP_DIFFUSION"}

    def estimate_fair_value(self, spike_info: dict, surprise_zscore: float|None=None) -> float:
        pre=float(spike_info["pre_price"])
        spike=float(spike_info["spike_size"])
        if surprise_zscore is None or not np.isfinite(float(surprise_zscore)):
            return pre+spike
        alpha=float(self.cfg.get("fair_value_alpha",0.6))
        impact=alpha*np.sign(spike)*min(abs(float(surprise_zscore)),2.0)*abs(spike)*0.7
        return pre+float(impact)

    def ou_retracement(self, df_m5: pd.DataFrame, window: int=20) -> tuple:
        if df_m5 is None or len(df_m5)<window+5:return 0.0,999.0,0.0
        prices=pd.to_numeric(df_m5.close,errors="coerce").tail(window+1).to_numpy(dtype=float)
        if np.any(~np.isfinite(prices)) or np.any(prices<=0):return 0.0,999.0,0.0
        logs=np.log(prices); x=logs[:-1]; y=logs[1:]
        if np.std(x)<1e-12:return 0.0,999.0,0.0
        beta,intercept=np.polyfit(x,y,1)
        if not 0.0<float(beta)<1.0:return 0.0,999.0,0.0
        theta=-math.log(float(beta))/5.0
        mu=float(intercept)/(1.0-float(beta))
        resid=y-(float(beta)*x+float(intercept))
        innovation=float(np.std(resid,ddof=1))
        sigma_eq=innovation/math.sqrt(max(1e-12,1.0-float(beta)**2))
        if sigma_eq<1e-12:return 0.0,999.0,theta
        z=(float(logs[-1])-mu)/sigma_eq
        half_life=math.log(2.0)/theta if theta>0 else 999.0
        return float(z),float(half_life),float(theta)

    def hawkes_intensity_decay(self, df_m5: pd.DataFrame, base_lambda: float=0.5,
                               alpha: float=0.6, beta: float=0.8) -> float:
        if df_m5 is None or len(df_m5)<5:return base_lambda
        atr=self._atr(df_m5)
        close=pd.to_numeric(df_m5.close,errors="coerce")
        returns=close.pct_change().abs()
        events=(returns>(0.3*atr/close.replace(0,np.nan))).fillna(False).astype(int)
        decay=sum(alpha*math.exp(-beta*i) for i in range(1,min(20,len(events))) if int(events.iloc[-i])==1)
        return float(base_lambda+decay)

    def cusum_continuation(self, df_m5: pd.DataFrame, direction: str, threshold: float=0.001) -> dict:
        close=pd.to_numeric(df_m5.close,errors="coerce").dropna()
        if len(close)<8:return {"confirmed":False,"score":0.0}
        returns=np.diff(np.log(close.to_numpy()))
        signed=returns if direction=="BUY" else -returns
        pos=neg=0.0
        for value in signed[-12:]:
            pos=max(0.0,pos+float(value)-threshold/10)
            neg=min(0.0,neg+float(value)+threshold/10)
        score=max(pos,abs(neg))
        return {"confirmed":bool(pos>threshold),
                "score":round(float(pos),6)}

    def generate_entry_zones(self, spike_info: dict, df_m5: pd.DataFrame,
                             surprise_zscore: float|None=None, event_ts_ms: int|None=None) -> dict:
        if not spike_info.get("detected"):return {"action":"NO_SPIKE","execution_enabled":False}
        if df_m5 is None or df_m5.empty:return {"action":"INSUFFICIENT_POST_EVENT_BARS","execution_enabled":False}
        pre=float(spike_info["pre_price"]); post=float(spike_info["post_price"])
        spike=float(spike_info["spike_size"]); atr=float(spike_info["atr_m5"])
        if not np.isfinite(spike) or not np.isfinite(atr) or abs(spike)<=0 or atr<=0:
            return {"action":"INVALID_SPIKE","execution_enabled":False}
        ratio=float(spike_info["spike_atr_ratio"])
        retrace=0.50 if ratio>4 else 0.40 if ratio>2.5 else 0.35
        direction="BUY" if spike>0 else "SELL"
        zone=post-retrace*spike
        current=float(df_m5.close.iloc[-1])
        reached=(current<=zone if direction=="BUY" else current>=zone)
        z,half_life,theta=self.ou_retracement(df_m5)
        post_frame=df_m5
        if event_ts_ms is not None and "ts" in df_m5.columns:
            ts=pd.to_numeric(df_m5["ts"],errors="coerce")
            ts_ms=ts.where(ts>=10_000_000_000,ts*1000)
            event_cutoff=float(event_ts_ms)
            if event_cutoff<10_000_000_000:event_cutoff*=1000
            post_frame=df_m5.loc[ts_ms>=event_cutoff].copy()
        hawkes=self.hawkes_intensity_decay(post_frame)
        continuation=self.cusum_continuation(post_frame,direction)
        fair_value=self.estimate_fair_value(spike_info,surprise_zscore)
        volume_ok=False
        volume_state="UNAVAILABLE"
        if "volume" in post_frame.columns:
            vols=pd.to_numeric(post_frame.volume,errors="coerce").tail(3).to_numpy(dtype=float)
            if len(vols)>=3 and np.all(np.isfinite(vols)) and np.all(vols>=0):
                volume_ok=bool(vols[-1]<=np.mean(vols[:-1]))
                volume_state="CANDLE_VOLUME_PROXY"
        wait_min=max(5.0,min(15.0,half_life if np.isfinite(half_life) else 15.0))
        sl=float(spike_info["spike_low"])-0.3*atr if spike>0 else float(spike_info["spike_high"])+0.3*atr
        tp1=zone+0.5*abs(spike)*np.sign(spike)
        tp2=zone+1.0*abs(spike)*np.sign(spike)
        risk=abs(zone-sl)
        retrace_confirmed=bool(reached and abs(z)<1.5 and risk>0)
        continuation_confirmed=bool(continuation.get("confirmed") and hawkes>=0.5)
        if retrace_confirmed:
            action="RETRACE_SETUP"
        elif continuation_confirmed:
            action="CONTINUATION_SETUP"
        else:
            action="WAIT_FOR_CONFIRMATION"
        return {"action":action,"direction":direction,"setup_type":action,
                "spike_pips":round(abs(spike)/self.pip,1),
                "spike_atr_ratio":round(ratio,2),"entry_zone":float(zone),\n                "merton_jump_probability":spike_info.get("merton_jump_probability"),\n                "merton":spike_info.get("merton") or {},
                "current_price":current,"retrace_pct":retrace,
                "retrace_reached":reached,"retrace_confirmed":retrace_confirmed,
                "sl_reference":sl,"tp1_reference":float(tp1),"tp2_reference":float(tp2),
                "risk_reward_tp1":round(abs(tp1-zone)/risk,2) if risk>0 else None,
                "estimated_wait_min":round(wait_min,1),"ou_z":round(z,3),
                "ou_half_life_min":round(half_life,2),"ou_theta_per_min":round(theta,6),
                "hawkes_intensity":round(hawkes,3),"continuation":continuation,
                "post_event_candles":len(post_frame),"continuation_data_state":"READY" if len(post_frame)>=8 else "INSUFFICIENT_POST_EVENT_CANDLES",
                "continuation_confirmed":continuation_confirmed,
                "volume_confirmation":volume_ok,"volume_state":volume_state,
                "fair_value_reference":float(fair_value),
                "surprise_state":"AVAILABLE" if surprise_zscore is not None else "MISSING_NOT_INFERRED",
                "execution_enabled":False,"broker_order_sent":False}
