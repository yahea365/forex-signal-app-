"""Keyless BiQuote FX quotes and closed OHLC feed for Elia Trade. Read-only; no orders."""
from __future__ import annotations
from datetime import datetime, timezone
from threading import Event, RLock, Thread
from typing import Any, Callable
import time
import httpx

BASE="https://biquote.io"
SYMBOLS=("EURUSD","GBPUSD","USDJPY")
PIP_SIZE={"EURUSD":0.0001,"GBPUSD":0.0001,"USDJPY":0.01}
MAX_SPREAD_PIPS={"EURUSD":0.8,"GBPUSD":1.2,"USDJPY":3.0}
PRICE_DECIMALS={"EURUSD":5,"GBPUSD":5,"USDJPY":3}
FRAMES={"M5":("5m",300_000),"M15":("15m",900_000),"H1":("1h",3_600_000),"H4":("4h",14_400_000),"D1":("1d",86_400_000)}

def _timestamp(value:Any)->int|None:
    if not isinstance(value,str): return None
    try:
        dt=datetime.fromisoformat(value.replace("Z","+00:00"))
        if dt.tzinfo is None:return None
        return int(dt.astimezone(timezone.utc).timestamp()*1000)
    except ValueError:return None

class BiQuoteFxFeed:
    def __init__(self,on_quote:Callable[[str,dict[str,Any]],None],
                 on_candles:Callable[[dict[str,dict[str,list[dict[str,Any]]]]],None],
                 http_client:Any|None=None,timeout:float=7.0,
                 quote_interval:float=15.0,candle_interval:float=300.0):
        self.http=http_client or httpx.Client(timeout=timeout)
        self.owns_http=http_client is None
        self.timeout=timeout; self.quote_interval=max(10.0,quote_interval)
        self.candle_interval=max(60.0,candle_interval)
        self.on_quote=on_quote; self.on_candles=on_candles
        self.stop_event=Event(); self.thread=None; self.lock=RLock()
        self.last_quote_at=None; self.last_candle_at=None
        self.last_error=None; self.quote_count=0; self.candle_count=0
        self.started=False

    def _get_json(self,url:str,params:dict|None=None):
        r=self.http.get(url,params=params,headers={"Accept":"application/json"},timeout=self.timeout)
        if r.status_code!=200: raise RuntimeError(f"BiQuote HTTP {r.status_code}")
        return r.json()

    def refresh_quotes(self,now_ms:int|None=None):
        now_ms=int(time.time()*1000) if now_ms is None else int(now_ms)
        for symbol in SYMBOLS:
            try:
                q=self._get_json(f"{BASE}/api/{symbol}",{"allowStale":"false"})
                if not isinstance(q,dict): raise ValueError("invalid quote")
                ts=_timestamp(q.get("timestamp") or q.get("lastQuoteAt"))
                bid,ask=float(q.get("bid")),float(q.get("ask"))
                age=q.get("quoteAgeSeconds")
                pip=PIP_SIZE[symbol]; decimals=PRICE_DECIMALS[symbol]
                spread_pips=(ask-bid)/pip if ask>bid>0 else float("inf")
                precision_ok=(abs(bid-round(bid,decimals))<=1e-8 and
                              abs(ask-round(ask,decimals))<=1e-8)
                if (ts is None or bid<=0 or ask<=bid or not precision_ok
                    or spread_pips>MAX_SPREAD_PIPS[symbol] or q.get("stale") is True
                    or q.get("marketState")!="open" or now_ms-ts<0 or now_ms-ts>30_000
                    or (isinstance(age,(int,float)) and age>30)
                    or not isinstance(q.get("source"),str) or not q["source"].strip()):
                    raise ValueError("quote stale, closed, unattributed, imprecise, or excessive spread")
                quote={"bid":bid,"ask":ask,"ts":ts,"source":"BiQuote:"+q["source"],
                       "provider":"BiQuote","market_state":q.get("marketState"),
                       "spread_pips":round(spread_pips,3),"pip_size":pip,
                       "price_decimals":decimals}
                self.on_quote(symbol,quote)
                with self.lock:
                    self.last_quote_at=now_ms; self.quote_count+=1; self.last_error=None
            except Exception as exc:
                with self.lock:self.last_error=f"{symbol}: {type(exc).__name__}"

    def refresh_candles(self,now_ms:int|None=None):
        now_ms=int(time.time()*1000) if now_ms is None else int(now_ms)
        result={}
        for symbol in SYMBOLS:
            result[symbol]={}
            for tf,(interval,duration) in FRAMES.items():
                body=self._get_json(f"{BASE}/api/{symbol}/ohlc",{"interval":interval,"limit":200})
                rows=body.get("bars") if isinstance(body,dict) else None
                if not isinstance(rows,list): raise ValueError(f"{symbol} {tf}: missing bars")
                out=[]
                for row in rows:
                    if not isinstance(row,dict) or row.get("isOpen") is True: continue
                    ts=_timestamp(row.get("openTime"))
                    if ts is None or ts+duration>now_ms: continue
                    try:o,h,l,c=(float(row[k]) for k in ("open","high","low","close"))
                    except (KeyError,TypeError,ValueError):continue
                    decimals=PRICE_DECIMALS[symbol]
                    if any(abs(value-round(value,decimals))>1e-8 for value in (o,h,l,c)): continue
                    if not (0<l<=min(o,c)<=max(o,c)<=h): continue
                    out.append({"ts":ts,"open":o,"high":h,"low":l,"close":c,"complete":True})
                out.sort(key=lambda x:x["ts"])
                if len(out)<60: raise ValueError(f"{symbol} {tf}: fewer than 60 closed bars")
                # Keep original timestamps; validators explicitly allow the normal Friday-to-Sunday FX closure.
                result[symbol][tf]=out[-200:]
        self.on_candles(result)
        with self.lock:
            self.last_candle_at=now_ms; self.candle_count+=1; self.last_error=None
        return result

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():return
            self.stop_event.clear(); self.started=True
            self.thread=Thread(target=self._run,name="biquote-fx-feed",daemon=True)
            self.thread.start()

    def _refresh_candles_safe(self):
        try:self.refresh_candles()
        except Exception as exc:
            with self.lock:self.last_error=f"candles: {type(exc).__name__}"

    def _run(self):
        last_candles=0.0
        while not self.stop_event.is_set():
            self.refresh_quotes()
            now=time.monotonic()
            if now-last_candles>=self.candle_interval:
                Thread(target=self._refresh_candles_safe,name="biquote-fx-candles",daemon=True).start()
                last_candles=now
            self.stop_event.wait(self.quote_interval)
        with self.lock:self.started=False

    def stop(self,join_timeout:float=3.0):
        self.stop_event.set()
        with self.lock: thread=self.thread
        if thread and thread.is_alive() and thread is not __import__("threading").current_thread():
            thread.join(timeout=join_timeout)
        if self.owns_http:
            try:self.http.close()
            except Exception:pass

    def status(self):
        with self.lock:
            return {"provider":"BiQuote FX","configured":True,"started":bool(self.thread and self.thread.is_alive()),
                    "connected":self.last_quote_at is not None and int(time.time()*1000)-self.last_quote_at<=30_000,
                    "last_quote_at":self.last_quote_at,"last_candle_at":self.last_candle_at,
                    "quote_count":self.quote_count,"candle_refresh_count":self.candle_count,
                    "last_error":self.last_error,"api_key_exposed":False}
