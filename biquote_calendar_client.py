"""BiQuote public forex economic calendar adapter.
Display-only; calendar coverage targets USD/EUR/GBP/JPY and never authorizes trades.
"""
from __future__ import annotations
from datetime import datetime, timezone, timedelta
from typing import Any
import time
import httpx

BASE_URL="https://biquote.io/api/calendar"
COUNTRIES="US,EU,GB,JP,DE,FR,IT,ES,IE,NL,BE,AT,PT,GR,FI"
CURRENCIES={"USD","EUR","GBP","JPY"}
COUNTRY_CURRENCY={
    "US":"USD","EU":"EUR","EMU":"EUR","EA":"EUR","EZ":"EUR",
    "GB":"GBP","JP":"JPY","DE":"EUR","FR":"EUR","IT":"EUR","ES":"EUR",
    "IE":"EUR","NL":"EUR","BE":"EUR","AT":"EUR","PT":"EUR",
    "GR":"EUR","FI":"EUR","LU":"EUR","CY":"EUR","MT":"EUR",
    "SI":"EUR","SK":"EUR","EE":"EUR","LV":"EUR","LT":"EUR",
}

def _ms(value: Any) -> int | None:
    if not isinstance(value,str): return None
    try:
        dt=datetime.fromisoformat(value.replace("Z","+00:00"))
        if dt.tzinfo is None: return None
        return int(dt.astimezone(timezone.utc).timestamp()*1000)
    except ValueError:
        return None

def _normalize(row: Any) -> dict[str,Any] | None:
    if not isinstance(row,dict): return None
    currency=str(row.get("currency") or "").upper()
    country=str(row.get("countryCode") or row.get("country") or "").upper()
    currency=currency if currency in CURRENCIES else COUNTRY_CURRENCY.get(country)
    impact=str(row.get("importance") or row.get("impact") or "").lower()
    if currency not in CURRENCIES or impact not in {"high","medium","low"}:
        return None
    raw_time=row.get("time") or row.get("date")
    time_mode=str(row.get("timeMode") or row.get("time_mode") or "unknown").lower()
    ts=_ms(raw_time) if time_mode=="exact" else None
    if ts is None and time_mode=="exact":
        return None
    date_utc=(str(raw_time)[:10] if isinstance(raw_time,str) and len(raw_time)>=10
              else None)
    if not date_utc and ts:
        date_utc=datetime.fromtimestamp(ts/1000,timezone.utc).date().isoformat()
    return {
        "id":str(row.get("id") or row.get("eventId") or ""),
        "event_id":str(row.get("eventId") or ""),
        "name":str(row.get("name") or row.get("title") or "Economic release")[:180],
        "currency":currency,"country_code":country,"impact":impact,
        "event_at_ms":ts,"time_mode":time_mode,"date_utc":date_utc,
        "all_day":time_mode!="exact",
        "actual":row.get("actual"),"forecast":row.get("forecast"),
        "previous":row.get("previous"),"revised_previous":row.get("revisedPrevious"),
        "unit":row.get("unit"),"multiplier":row.get("multiplier"),
        "source":"BiQuote calendar","source_url":row.get("sourceUrl"),
    }

class BiQuoteCalendarClient:
    def __init__(self,http_client:Any|None=None,timeout:float=10.0):
        self.http=http_client or httpx.Client(timeout=timeout)
        self.owns_http=http_client is None
        self.timeout=timeout
        self.cache=None
        self.cached_at=None
        self.status_value="not_started"

    def _request_list(self,url:str,params:dict[str,Any])->list[Any]:
        response=self.http.get(url,params=params,
            headers={"Accept":"application/json"},timeout=self.timeout)
        response.raise_for_status()
        body=response.json()
        if not isinstance(body,list):
            raise ValueError("calendar response must be a JSON array")
        return body

    def fetch(self,now_ms:int|None=None,force_refresh:bool=False)->dict[str,Any]:
        now_ms=int(time.time()*1000) if now_ms is None else int(now_ms)
        today=datetime.fromtimestamp(now_ms/1000,timezone.utc).date()
        start=(today-timedelta(days=1)).isoformat()
        end=(today+timedelta(days=7)).isoformat()
        if not force_refresh and self.cache is not None and self.cached_at is not None and 0<=now_ms-self.cached_at<5*60_000:
            return dict(self.cache)
        range_rows=[]; upcoming_rows=[]
        range_ok=upcoming_ok=False
        errors=[]
        try:
            range_rows=self._request_list(BASE_URL,{"countries":COUNTRIES,
                "importance":"low","from":start,"to":end,"limit":500})
            range_ok=True
        except (httpx.HTTPError,ValueError,TypeError) as exc:
            errors.append("range_"+type(exc).__name__)
        try:
            upcoming_rows=self._request_list(BASE_URL+"/upcoming",{
                "countries":COUNTRIES,"importance":"low","limit":500})
            upcoming_ok=True
        except (httpx.HTTPError,ValueError,TypeError) as exc:
            errors.append("upcoming_"+type(exc).__name__)

        merged={}
        invalid_rows=0
        for row in range_rows+upcoming_rows:
            normalized=_normalize(row)
            if normalized is None:
                invalid_rows+=1
                continue
            key=(normalized["id"] or
                 "|".join((normalized["currency"],normalized["name"],
                           str(normalized["event_at_ms"] or normalized["date_utc"]))))
            merged[key]=normalized
        events=list(merged.values())
        events.sort(key=lambda e:(e.get("event_at_ms") or
            (_ms((e.get("date_utc") or "")+"T00:00:00Z") or 0),e["name"]))
        truncated=len(range_rows)>=500 or len(upcoming_rows)>=500
        complete=bool(range_ok and upcoming_ok and events and not truncated)
        self.status_value=("received" if events else
                           "partial" if range_ok or upcoming_ok else "unavailable")
        result={
            "status":"available" if complete else "unknown",
            "source":"BiQuote Economic Calendar",
            "checked_at":now_ms,"provider_fetched_at":now_ms,
            "events":events,"event_count":len(events),
            "coverage_start":start,"coverage_end":(today+timedelta(days=30)).isoformat(),
            "coverage_scope":"USD/EUR/GBP/JPY; US, EU, GB, JP and euro-area member-country releases",
            "coverage_complete":complete,"truncated":truncated,
            "invalid_rows_skipped":invalid_rows,
            "range_endpoint_ok":range_ok,"upcoming_endpoint_ok":upcoming_ok,
            "upcoming_horizon_days":30,
            "full_pair_gate_clear":False,"advisory_only":True,
            "errors":errors,
            "reason":("تقویم بازه جاری و رویدادهای ۳۰ روز آینده دریافت شد"
                      if complete else "تقویم جزئی است؛ رویدادهای دریافت‌شده نمایش داده می‌شوند اما پوشش کامل تأیید نشده است"),
        }
        self.cache=result
        self.cached_at=now_ms
        return dict(result)

    def _unknown(self,reason:str)->dict[str,Any]:
        return {"status":"unknown","source":"BiQuote Economic Calendar",
            "checked_at":None,"events":[],"coverage_complete":False,
            "full_pair_gate_clear":False,"advisory_only":True,"reason":reason}

    def status(self)->dict[str,Any]:
        return {"provider":"BiQuote Economic Calendar","configured":True,
            "status":self.status_value,
            "cache_age_ms":None if self.cached_at is None else
                max(0,int(time.time()*1000)-self.cached_at),
            "api_key_exposed":False}

    def close(self):
        if self.owns_http:self.http.close()
