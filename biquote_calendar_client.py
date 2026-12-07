"""BiQuote public forex economic calendar adapter. Display-only; never claims complete pair coverage."""
from __future__ import annotations
from datetime import datetime, timezone, timedelta
from typing import Any
import time
import httpx

URL="https://biquote.io/api/calendar"

def _ms(value: Any) -> int | None:
    if not isinstance(value,str): return None
    try:
        dt=datetime.fromisoformat(value.replace("Z","+00:00"))
        if dt.tzinfo is None: return None
        return int(dt.astimezone(timezone.utc).timestamp()*1000)
    except ValueError: return None

class BiQuoteCalendarClient:
    def __init__(self,http_client:Any|None=None,timeout:float=8.0):
        self.http=http_client or httpx.Client(timeout=timeout)
        self.owns_http=http_client is None
        self.timeout=timeout
        self.cache=None
        self.cached_at=None
        self.status_value="not_started"

    def fetch(self,now_ms:int|None=None)->dict[str,Any]:
        now_ms=int(time.time()*1000) if now_ms is None else int(now_ms)
        today=datetime.fromtimestamp(now_ms/1000,timezone.utc).date()
        start=(today-timedelta(days=1)).isoformat()
        end=(today+timedelta(days=7)).isoformat()
        if self.cache is not None and self.cached_at is not None and 0<=now_ms-self.cached_at<5*60_000:
            body=self.cache; fetched=self.cached_at
        else:
            try:
                r=self.http.get(URL,params={"countries":"US,EU,GB","importance":"low","from":start,"to":end,"limit":500},
                                headers={"Accept":"application/json"},timeout=self.timeout)
                if r.status_code!=200:
                    self.status_value=f"http_{r.status_code}"
                    return self._unknown("تقویم اقتصادی در دسترس نیست")
                body=r.json()
                if not isinstance(body,list):
                    self.status_value="invalid_payload"
                    return self._unknown("ساختار تقویم اقتصادی نامعتبر است")
                self.cache=body; self.cached_at=now_ms; fetched=now_ms
            except (httpx.HTTPError,ValueError,TypeError):
                self.status_value="network_or_payload_error"
                return self._unknown("خطا در دریافت تقویم اقتصادی")
        events=[]; invalid_rows=0
        country_currency={"US":"USD","EU":"EUR","GB":"GBP","DE":"EUR","FR":"EUR","IT":"EUR","ES":"EUR"}
        for row in body:
            if not isinstance(row,dict):
                invalid_rows+=1; continue
            currency=str(row.get("currency") or "").upper()
            country=str(row.get("countryCode") or "").upper()
            currency=currency if currency in {"USD","EUR","GBP"} else country_currency.get(country)
            impact=str(row.get("importance") or "").lower()
            time_mode=str(row.get("timeMode") or "unknown").lower()
            raw_time=row.get("time")
            ts=_ms(raw_time) if time_mode=="exact" else None
            if currency not in {"USD","EUR","GBP"} or impact not in {"high","medium","low"}:
                invalid_rows+=1; continue
            date_utc=str(raw_time)[:10] if isinstance(raw_time,str) and len(raw_time)>=10 else None
            if ts is None and time_mode=="exact":
                invalid_rows+=1; continue
            events.append({"name":str(row.get("name") or "Economic release")[:180],
                "currency":currency,"impact":impact,"event_at_ms":ts,"time_mode":time_mode,
                "date_utc":date_utc,"all_day":time_mode=="date",
                "actual":row.get("actual"),"forecast":row.get("forecast"),"previous":row.get("previous"),
                "source":"BiQuote calendar","source_url":row.get("sourceUrl")})
        truncated=len(body)>=500 or invalid_rows>0
        start_ms=int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp()*1000)
        end_ms=int((datetime.fromisoformat(end)+timedelta(days=1)).replace(tzinfo=timezone.utc).timestamp()*1000)
        complete=bool(events) and not truncated
        self.status_value="received" if events else "empty"
        return {"status":"available" if complete else "unknown","source":"BiQuote Economic Calendar",
                "checked_at":now_ms,"provider_fetched_at":fetched,"events":events,
                "coverage_start_ms":start_ms,"coverage_end_ms":end_ms,
                "coverage_start":start,"coverage_end":end,
                "coverage_scope":"USD/EUR/GBP releases from documented multi-feed calendar",
                "coverage_complete":complete,"truncated":truncated,
                "full_pair_gate_clear":False,
                "reason":"تقویم چندمنبعی EUR/USD/GBP دریافت و اعتبارسنجی شد" if complete else "تقویم ناقص یا فاقد رویداد معتبر است؛ سیگنال مسدود می‌ماند"}

    def _unknown(self,reason:str)->dict[str,Any]:
        return {"status":"unknown","source":"BiQuote Economic Calendar","checked_at":None,
                "events":[],"coverage_complete":False,"full_pair_gate_clear":False,"reason":reason}

    def status(self)->dict[str,Any]:
        return {"provider":"BiQuote Economic Calendar","configured":True,"status":self.status_value,
                "cache_age_ms":None if self.cached_at is None else max(0,int(time.time()*1000)-self.cached_at),
                "api_key_exposed":False}

    def close(self):
        if self.owns_http:self.http.close()
