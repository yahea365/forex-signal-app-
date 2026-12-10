"""Event-aware ELIA QUANT news intelligence.

PRE_NEWS (-30m..-1m), FREEZE (-1m..+3m), POST_NEWS (+3m..+60m).
The golden retracement window is strictly +5m..+20m. Continuation is
evaluated separately. Missing tick-size, surprise, or calendar fields remain
explicitly unavailable; no synthetic values are substituted.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
import pandas as pd
from .pre_news import PreNewsPredictor
from .post_news import NewsSpikeModel

class NewsEngine:
    PHASE_PRE="PRE_NEWS"
    PHASE_FREEZE="FREEZE"
    PHASE_POST="POST_NEWS"
    GOLDEN_START_MIN=5.0
    GOLDEN_END_MIN=20.0

    def __init__(self,cfg:dict|None=None):
        self.cfg=cfg or {}
        self.pre=PreNewsPredictor(self.cfg)
        self.post=NewsSpikeModel(self.cfg)

    @staticmethod
    def _dt(value:Any):
        if value is None:return None
        try:
            if isinstance(value,(int,float)) or str(value).strip().replace(".","",1).isdigit():
                number=float(value)
                return datetime.fromtimestamp(number/1000 if number>10**11 else number,tz=timezone.utc)
            raw=str(value).strip()
            if len(raw)<=10 and "T" not in raw and " " not in raw:return None
            parsed=datetime.fromisoformat(raw.replace("Z","+00:00"))
            return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
        except (ValueError,TypeError,OverflowError,OSError):return None

    def phase_for(self,now:datetime,news_time:datetime)->str:
        delta=(now-news_time).total_seconds()/60
        if -30<=delta<-1:return self.PHASE_PRE
        if -1<=delta<3:return self.PHASE_FREEZE
        if 3<=delta<=60:return self.PHASE_POST
        return "OUTSIDE"

    @staticmethod
    def _event_currency(event:dict)->str:
        raw=str(event.get("currency") or event.get("country_currency") or event.get("country") or "").upper()
        mapping={"UNITED STATES":"USD","US":"USD","USA":"USD","EURO AREA":"EUR",
                 "EU":"EUR","EUROZONE":"EUR","UNITED KINGDOM":"GBP","UK":"GBP",
                 "JAPAN":"JPY","JP":"JPY"}
        return mapping.get(raw,raw)

    def _events_for(self,snapshot:dict,symbol:str):
        currencies={"EURUSD":{"EUR","USD"},"GBPUSD":{"GBP","USD"},
                    "USDJPY":{"USD","JPY"}}.get(symbol,set())
        root=snapshot.get("news") or {}
        events=root.get("events") if isinstance(root,dict) else []
        out=[]
        for event in events if isinstance(events,list) else []:
            if not isinstance(event,dict):continue
            currency=self._event_currency(event)
            impact=str(event.get("impact") or event.get("importance") or event.get("impact_level") or "").lower()
            if currency not in currencies:continue
            if not any(x in impact for x in ("high","3","red","forte")):continue
            dt=self._dt(event.get("timestamp") or event.get("time") or event.get("datetime") or event.get("event_ts"))
            if dt is not None:out.append((dt,event))
        return sorted(out,key=lambda x:x[0])

    @staticmethod
    def _ohlc_frame(rows):
        if not isinstance(rows,list) or not rows:return pd.DataFrame()
        clean=[]
        for row in rows:
            if not isinstance(row,dict) or not all(k in row for k in ("open","high","low","close")):continue
            try:
                vals=[float(row[k]) for k in ("open","high","low","close")]
                if not all(pd.notna(v) for v in vals) or min(vals)<=0:continue
                if vals[2]>min(vals[0],vals[3]) or vals[1]<max(vals[0],vals[3]):continue
                clean.append(row)
            except (TypeError,ValueError,OverflowError):continue
        return pd.DataFrame(clean)

    @staticmethod
    def _tick_frame(rows):
        if not isinstance(rows,list):return pd.DataFrame()
        required=("bid_price","ask_price","bid_vol","ask_vol")
        clean=[]
        for row in rows:
            if not isinstance(row,dict) or not all(k in row for k in required):continue
            try:
                values=[float(row[k]) for k in required]
                if not all(pd.notna(v) for v in values) or values[0]<=0 or values[1]<values[0] or values[2]<0 or values[3]<0:continue
                clean.append({**row,**dict(zip(required,values))})
            except (TypeError,ValueError,OverflowError):continue
        return pd.DataFrame(clean)

    @staticmethod
    def _surprise(event:dict):
        actual=event.get("actual");forecast=event.get("forecast")
        scale=event.get("forecast_std") or event.get("forecast_sigma")
        if actual is None or forecast is None or scale is None:
            return None,"MISSING_ACTUAL_FORECAST_OR_SCALE"
        try:
            scale=float(scale)
            if scale<=0:return None,"INVALID_SURPRISE_SCALE"
            return (float(actual)-float(forecast))/scale,"STANDARDIZED_SURPRISE_AVAILABLE"
        except (TypeError,ValueError,OverflowError):
            return None,"INVALID_SURPRISE_FIELDS"

    def evaluate(self,snapshot:dict,now:datetime|None=None)->dict:
        now=now or datetime.fromtimestamp(float(snapshot.get("now_ms") or 0)/1000,tz=timezone.utc)
        result={"engine_id":"NEWS-INTELLIGENCE-2","state":"EVENT_AWARE",
                "phases":{},"windows":{"pre_minutes":[-30,-1],"freeze_minutes":[-1,3],
                "post_minutes":[3,60],"golden_retracement_minutes":[5,20]},
                "execution_enabled":False,"can_block_or_modify_signals":False}
        bars=snapshot.get("bars") or {}
        ticks_root=snapshot.get("ticks") or {}
        for symbol in ("EURUSD","GBPUSD","USDJPY"):
            symbol_bars=bars.get(symbol) or {}
            pip_size=0.01 if symbol=="USDJPY" else 0.0001
            self.pre.pip=pip_size
            self.post.pip=pip_size
            m5=self._ohlc_frame(symbol_bars.get("M5") or [])
            raw_ticks=ticks_root.get(symbol) or []
            ticks=self._tick_frame(raw_ticks)
            events=self._events_for(snapshot,symbol)
            active=[]
            for event_time,event in events:
                phase=self.phase_for(now,event_time)
                if phase!="OUTSIDE":active.append((event_time,event,phase))
            if not active:
                result["phases"][symbol]={"phase":"OUTSIDE","action":"IDLE",
                    "next_high_impact_event":events[0][0].isoformat() if events else None,
                    "calendar_state":(snapshot.get("news") or {}).get("status","UNKNOWN"),
                    "reason":"NO_ACTIVE_HIGH_IMPACT_EVENT","execution_enabled":False}
                continue
            event_time,event,phase=active[-1]
            delta=(now-event_time).total_seconds()/60
            base={"delta_min":round(delta,2),"event_name":event.get("title") or event.get("name"),
                  "event_currency":self._event_currency(event),"event_time_utc":event_time.isoformat(),
                  "execution_enabled":False,"signal_vote":False}
            if phase==self.PHASE_FREEZE:
                item={**base,"phase":phase,"action":"FREEZE",
                      "reason":"T_MINUS_1_TO_T_PLUS_3_SPREAD_AND_PRICE_DISCOVERY_RISK",
                      "window_state":"FREEZE","broker_execution_enabled":False}
            elif phase==self.PHASE_PRE:
                pred=self.pre.predict(ticks,m5)
                item={**base,"phase":phase,
                      "action":"PRE_NEWS_DIRECTIONAL_WATCH" if pred.get("actionable") else "WATCH_OFI_UNAVAILABLE_OR_UNCONFIRMED",
                      "reason":"REAL_BID_ASK_SIZE_REQUIRED" if not pred.get("actionable") else "REAL_OFI_CANDLE_AND_VWAP_AGREEMENT",
                      "prediction":pred,"window_state":"PRE_RELEASE",
                      "tick_rows_received":len(raw_ticks) if isinstance(raw_ticks,list) else 0,
                      "real_ofi_ready":pred.get("ofi_data_state")=="REAL_BID_ASK_SIZE",
                      "pre_release_risk_alert":True,"position_exit_review_required":True}
            else:
                surprise,surprise_state=self._surprise(event)
                golden=self.GOLDEN_START_MIN<=delta<=self.GOLDEN_END_MIN
                if delta<self.GOLDEN_START_MIN:
                    item={**base,"phase":phase,"action":"WAIT_FOR_POST_SPIKE_CONFIRMATION",
                          "window_state":"POST_RELEASE_CONFIRMATION","golden_window":False,
                          "reason":"WAIT_UNTIL_T_PLUS_5"}
                else:
                    post_rows=[]
                    for row in m5.to_dict("records") if not m5.empty else []:
                        ts=row.get("ts")
                        try:
                            ts=float(ts)
                            if ts<10_000_000_000:ts*=1000
                            if ts>=event_time.timestamp()*1000:post_rows.append(row)
                        except (TypeError,ValueError,OverflowError):continue
                    post_frame=pd.DataFrame(post_rows) if post_rows else pd.DataFrame()
                    spike=self.post.detect_spike(post_frame)
                    if not spike.get("detected"):
                        item={**base,"phase":phase,"action":"MONITOR_POST_RELEASE",
                              "window_state":"GOLDEN_RETRACE" if golden else "CONTINUATION_MONITOR",
                              "golden_window":golden,"spike":spike,"surprise_state":surprise_state}
                    else:
                        plan=self.post.generate_entry_zones(spike,post_frame,surprise)
                        action=str(plan.get("action") or "")
                        is_retrace=action=="RETRACE_SETUP"
                        is_continuation=action=="CONTINUATION_SETUP"
                        if golden and is_retrace:
                            label="RETRACE_SETUP"
                        elif is_continuation:
                            label="CONTINUATION_SETUP"
                        elif not golden:
                            label="CONTINUATION_MONITOR" if plan.get("continuation",{}).get("confirmed") else "RETRACE_WINDOW_CLOSED"
                        else:
                            label="WAIT_FOR_RETRACE_CONFIRMATION"
                        item={**base,"phase":phase,"action":label,
                              "window_state":"GOLDEN_RETRACE" if golden else "CONTINUATION_MONITOR",
                              "golden_window":golden,"spike":spike,"entry_plan":plan,
                              "surprise_zscore":surprise,"surprise_state":surprise_state,
                              "retrace_entry_allowed":bool(golden and is_retrace),
                              "continuation_confirmed":bool(plan.get("continuation",{}).get("confirmed")),
                              "entry_window_policy":"RETRACE_ONLY_T_PLUS_5_TO_T_PLUS_20; CONTINUATION_MONITOR_TO_T_PLUS_60"}
            result["phases"][symbol]=item
        return result

def evaluate_news_intelligence(snapshot:dict)->dict:
    return NewsEngine({"pip_size":0.0001}).evaluate(snapshot)
