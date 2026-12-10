"""Three-stage ELIA QUANT news intelligence engine.

PRE_NEWS, FREEZE and POST_NEWS are observational research states only. The
engine never creates broker orders or alters the baseline signal decision.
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
        return str(event.get("currency") or event.get("country_currency") or event.get("country") or "").upper()

    def _events_for(self,snapshot:dict,symbol:str):
        currencies={"EURUSD":{"EUR","USD"},"GBPUSD":{"GBP","USD"},"USDJPY":{"USD","JPY"}}.get(symbol,set())
        root=snapshot.get("news") or {}
        events=root.get("events") if isinstance(root,dict) else []
        out=[]
        for event in events if isinstance(events,list) else []:
            if not isinstance(event,dict):continue
            currency=self._event_currency(event)
            impact=str(event.get("impact") or event.get("importance") or "").lower()
            if currency not in currencies:continue
            if not any(x in impact for x in ("high","3","red","forte")):continue
            dt=self._dt(event.get("event_at_ms") or event.get("timestamp_ms") or event.get("timestamp") or event.get("time") or event.get("datetime"))
            if dt is not None:out.append((dt,event))
        return sorted(out,key=lambda x:x[0])

    @staticmethod
    def _frame(rows):
        if not isinstance(rows,list) or not rows:return pd.DataFrame()
        clean=[r for r in rows if isinstance(r,dict) and all(k in r for k in ("open","high","low","close"))]
        return pd.DataFrame(clean)

    def evaluate(self,snapshot:dict,now:datetime|None=None)->dict:
        now=now or datetime.fromtimestamp(float(snapshot.get("now_ms") or 0)/1000,tz=timezone.utc)
        result={"engine_id":"NEWS-INTELLIGENCE-1","state":"SHADOW_RESEARCH",
                "phases":{},"execution_enabled":False,"can_block_or_modify_signals":False}
        bars=snapshot.get("bars") or {}
        ticks_root=snapshot.get("ticks") or {}
        for symbol in ("EURUSD","GBPUSD","USDJPY"):
            symbol_bars=bars.get(symbol) or {}
            m5=self._frame(symbol_bars.get("M5") or [])
            ticks=self._frame(ticks_root.get(symbol) or [])
            events=self._events_for(snapshot,symbol)
            active=[]
            for event_time,event in events:
                phase=self.phase_for(now,event_time)
                if phase!="OUTSIDE":
                    active.append((event_time,event,phase))
            if not active:
                result["phases"][symbol]={"phase":"OUTSIDE","action":"IDLE",
                    "next_high_impact_event":events[0][0].isoformat() if events else None,
                    "reason":"NO_ACTIVE_HIGH_IMPACT_EVENT","execution_enabled":False}
                continue
            event_time,event,phase=active[-1]
            delta=(now-event_time).total_seconds()/60
            pip_size=0.01 if "JPY" in symbol else 0.0001
            pre_model=self.pre if pip_size==0.0001 else PreNewsPredictor({**self.cfg,"pip_size":pip_size})
            post_model=self.post if pip_size==0.0001 else NewsSpikeModel({**self.cfg,"pip_size":pip_size})
            if phase==self.PHASE_FREEZE:
                item={"phase":phase,"action":"FREEZE","reason":"T_MINUS_1_TO_T_PLUS_3_SPREAD_RISK",
                      "delta_min":round(delta,2)}
            elif phase==self.PHASE_PRE:
                pred=pre_model.predict(ticks,m5)
                item={"phase":phase,"action":"WATCH" if not pred["actionable"] else "RESEARCH_CANDIDATE_PRE",
                      "reason":"REAL_OFI_REQUIRED_FOR_ACTIONABLE_PRE_NEWS",
                      "prediction":pred,"delta_min":round(delta,2),
                      "mandatory_exit_before_release":True}
            else:
                spike=post_model.detect_spike(m5)
                if not spike.get("detected"):
                    item={"phase":phase,"action":"WAIT_FOR_SPIKE","delta_min":round(delta,2),"spike":spike}
                elif delta<5 or int(spike.get("candles_ago",99))*5<5:
                    item={"phase":phase,"action":"WAIT_FOR_POST_SPIKE_CONFIRMATION",
                          "delta_min":round(delta,2),"spike":spike}
                else:
                    actual=event.get("actual");forecast=event.get("forecast")
                    surprise=None
                    try:
                        scale=float(event.get("forecast_std") or event.get("forecast_sigma"))
                        if actual is not None and forecast is not None and scale>0:
                            surprise=(float(actual)-float(forecast))/scale
                    except (TypeError,ValueError,OverflowError):pass
                    item={"phase":phase,"action":"ANALYZE_POST_NEWS",
                          "delta_min":round(delta,2),"spike":spike,
                          "entry_plan":post_model.generate_entry_zones(spike,m5,surprise)}
            item.update({"event_name":event.get("title") or event.get("name"),
                         "event_currency":self._event_currency(event),
                         "event_time_utc":event_time.isoformat(),
                         "execution_enabled":False,"signal_vote":False})
            result["phases"][symbol]=item
        return result

def evaluate_news_intelligence(snapshot:dict)->dict:
    return NewsEngine({"pip_size":0.0001}).evaluate(snapshot)
