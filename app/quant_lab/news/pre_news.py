"""Pre-announcement drift research model (OFI + M5 candles + VWAP drift).

OFI is only calculated when genuine bid/ask quote sizes are supplied. Mid-price
and candle volume are not silently substituted for order-book volume.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

class PreNewsPredictor:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.pip = float(cfg.get("pip_size", 0.0001))
        self.min_confidence = float(cfg.get("min_confidence", 0.40))
        self.min_ofi_z = float(cfg.get("min_ofi_z", 1.5))

    def compute_ofi(self, ticks: pd.DataFrame, n: int = 60) -> float:
        required = {"bid_price", "ask_price", "bid_vol", "ask_vol"}
        if ticks is None or len(ticks) < 20 or not required.issubset(ticks.columns):
            return 0.0
        df = ticks.tail(n).copy()
        mid = (pd.to_numeric(df.bid_price, errors="coerce") +
               pd.to_numeric(df.ask_price, errors="coerce")) / 2
        dp = mid.diff()
        flow = (pd.to_numeric(df.bid_vol, errors="coerce").fillna(0) * (dp >= 0).astype(float)
                - pd.to_numeric(df.ask_vol, errors="coerce").fillna(0) * (dp <= 0).astype(float))
        rolling = flow.rolling(20, min_periods=10).sum().dropna()
        std = float(rolling.std(ddof=1)) if len(rolling) > 1 else 0.0
        return float(flow.sum() / std) if np.isfinite(std) and std > 1e-12 else 0.0

    def candle_signal(self, df_m5: pd.DataFrame, lookback: int = 3) -> float:
        if df_m5 is None or len(df_m5) < lookback:
            return 0.0
        scores=[]
        for i in range(-lookback, 0):
            row=df_m5.iloc[i]
            rng=float(row.high)-float(row.low)
            scores.append(0.0 if rng <= 0 else (2.0 if i == -1 else 1.0) *
                          float(np.clip((float(row.close)-float(row.open))/rng, -1, 1)))
        return float(sum(scores)/4.0)

    def vwap_drift_z(self, df_m5: pd.DataFrame, window: int = 3) -> float:
        if df_m5 is None or len(df_m5) < 23 or "volume" not in df_m5.columns:
            return 0.0
        vol=pd.to_numeric(df_m5.volume, errors="coerce").fillna(0)
        close=pd.to_numeric(df_m5.close, errors="coerce")
        denom=vol.rolling(window).sum().replace(0, np.nan)
        vwap=(close.mul(vol).rolling(window).sum()/denom).dropna()
        drift=vwap.diff().dropna()
        if len(drift)<20:return 0.0
        sigma=float(drift.std(ddof=1))
        return float((drift.iloc[-1]-float(drift.mean()))/sigma) if sigma>1e-12 else 0.0

    def predict(self, ticks: pd.DataFrame, df_m5: pd.DataFrame) -> dict:
        has_real_ofi = ticks is not None and {"bid_price","ask_price","bid_vol","ask_vol"}.issubset(ticks.columns) and len(ticks)>=20
        ofi_z=self.compute_ofi(ticks)
        candle=self.candle_signal(df_m5)
        drift=self.vwap_drift_z(df_m5)
        score=float(0.5*np.tanh(ofi_z/2)+0.3*candle+0.2*np.tanh(drift/1.5))
        signs=[int(np.sign(ofi_z)),int(np.sign(candle)),int(np.sign(drift))]
        agreement=abs(sum(signs))/3.0
        confidence=abs(score)*agreement
        actionable=bool(has_real_ofi and abs(score)>self.min_confidence and
                        abs(ofi_z)>self.min_ofi_z and agreement>0.5 and
                        signs[0]!=0 and signs[0]==signs[1]==signs[2])
        return {"direction":"BUY" if score>0 else "SELL" if score<0 else "WAIT",
                "direction_score":round(score,4),"ofi_z":round(ofi_z,3),
                "candle_score":round(candle,3),"drift_z":round(drift,3),
                "agreement":round(agreement,3),"confidence":round(confidence,3),
                "actionable":actionable,"ofi_data_state":"REAL_BID_ASK_SIZE" if has_real_ofi else "MISSING_REAL_BID_ASK_SIZE",
                "execution_enabled":False}
