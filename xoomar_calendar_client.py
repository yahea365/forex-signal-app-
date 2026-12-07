"""XOOMAR public US macro calendar adapter. Display-only: it never clears full EUR/GBP news gate."""
from __future__ import annotations
from datetime import datetime, timezone, timedelta
from typing import Any
import time
import httpx

URL = "https://xoomar.com/api/markets/calendar"
SOURCE = "XOOMAR official-agency US macro calendar"

def _parse_ts(value: Any) -> int | None:
    if not isinstance(value, str): return None
    try:
        dt = datetime.fromisoformat(value.replace("Z","+00:00"))
        if dt.tzinfo is None: return None
        return int(dt.astimezone(timezone.utc).timestamp()*1000)
    except ValueError: return None

class XoomarCalendarClient:
    def __init__(self, http_client: Any | None = None, timeout: float = 8.0):
        self.http = http_client or httpx.Client(timeout=timeout)
        self.owns_http = http_client is None
        self.timeout = timeout
        self.cache = None
        self.cache_at = None
        self.etag = None
        self.status_value = "not_started"

    def fetch(self, now_ms: int | None = None) -> dict[str, Any]:
        now_ms = int(time.time()*1000) if now_ms is None else int(now_ms)
        today = datetime.fromtimestamp(now_ms/1000,timezone.utc).date()
        start, end = today.isoformat(), (today+timedelta(days=7)).isoformat()
        headers={"Accept":"application/json"}
        if self.etag: headers["If-None-Match"]=self.etag
        try:
            r=self.http.get(URL,params={"from":start,"to":end,"importance":"high"},headers=headers,timeout=self.timeout)
            if r.status_code == 304 and self.cache is not None:
                body=self.cache
            elif r.status_code == 200:
                body=r.json()
                if not isinstance(body,dict) or not isinstance(body.get("data"),list):
                    self.status_value="invalid_payload"
                    return self._unknown("ساختار تقویم خبری نامعتبر است")
                self.cache=body; self.cache_at=now_ms; self.etag=r.headers.get("ETag")
            else:
                self.status_value=f"http_{r.status_code}"
                return self._unknown("تقویم اخبار موقتاً در دسترس نیست")
            rows=[]
            for item in body["data"]:
                if not isinstance(item,dict): continue
                ts=_parse_ts(item.get("scheduledAt"))
                if ts is None: continue
                rows.append({"name":str(item.get("eventName") or "Economic release")[:180],
                    "source":str(item.get("source") or "")[:24],
                    "impact":str(item.get("importance") or "unknown").lower(),
                    "event_at_ms":ts,"currency":"USD",
                    "previous":item.get("previous"),"forecast":item.get("forecast"),"actual":item.get("actual"),
                    "unit":item.get("unit"),"period":item.get("periodLabel")})
            updated=_parse_ts(body.get("updatedAt"))
            age=now_ms-(self.cache_at or now_ms)
            fresh=(updated is not None and 0 <= now_ms-updated <= 24*60*60_000 and 0 <= age <= 15*60_000)
            self.status_value="received" if fresh else "stale_or_unverified"
            return {"status":"available" if fresh else "stale","source":SOURCE,
                    "checked_at":now_ms,"provider_updated_at":updated,
                    "coverage_start":start,"coverage_end":end,"events":rows,
                    "next_release_at":_parse_ts(body.get("nextReleaseAt")),
                    "attribution":body.get("attribution"),"docs":body.get("docs"),
                    "coverage_scope":"US macro releases only; not a complete EUR/GBP calendar",
                    "full_pair_gate_clear":False,"reason":"تقویم رسمی رویدادهای کلان آمریکا؛ فقط نمایش و هشدار USD"}
        except (httpx.HTTPError,ValueError,TypeError):
            self.status_value="network_or_payload_error"
            return self._unknown("خطا در دریافت تقویم اقتصادی")

    def _unknown(self, reason: str) -> dict[str, Any]:
        return {"status":"unknown","source":SOURCE,"checked_at":None,"events":[],
                "coverage_scope":"US macro only","full_pair_gate_clear":False,"reason":reason}

    def status(self) -> dict[str, Any]:
        return {"provider":SOURCE,"configured":True,"status":self.status_value,
                "cache_age_ms":None if self.cache_at is None else max(0,int(time.time()*1000)-self.cache_at),
                "api_key_exposed":False}

    def close(self):
        if self.owns_http: self.http.close()
