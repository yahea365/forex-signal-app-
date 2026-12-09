"""Dukascopy historical tick downloader and closed M15 candle builder.

Uses Dukascopy's public daily .bi5 files; no API key and no synthetic bars.
Only closed candles are returned. This module is read-only and never places orders.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
import lzma, struct, time
from typing import Any
import httpx

BASE = "https://datafeed.dukascopy.com/datafeed"
SYMBOLS = ("EURUSD", "GBPUSD")
RECORD = struct.Struct(">IIIff")
POINT = 100000

def _daily_url(symbol: str, day: datetime) -> str:
    return f"{BASE}/{symbol}/{day.year}/{day.month-1:02d}/{day.day:02d}_ticks.bi5"

def _decode_day(payload: bytes, day_start_ms: int) -> list[tuple[int,float]]:
    if not payload:
        return []
    raw = lzma.decompress(payload)
    if len(raw) % RECORD.size:
        raise ValueError("invalid Dukascopy BI5 record length")
    out=[]
    for offset in range(0,len(raw),RECORD.size):
        ms,ask,bid,_av,_bv=RECORD.unpack_from(raw,offset)
        if ask <= 0 or bid <= 0 or ask < bid:
            continue
        out.append((day_start_ms+ms, (ask+bid)/(2.0*POINT)))
    return out

def _continuous_m15_tail(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return only the latest uninterrupted sequence of valid real M15 candles."""
    parsed = {}
    for row in rows or []:
        try:
            ts = int(row.get("ts", row.get("timestamp")))
            o, h, l, c = (float(row[k]) for k in ("open", "high", "low", "close"))
            if ts > 0 and min(o, h, l, c) > 0 and h >= max(o, l, c) and l <= min(o, h, c):
                parsed[ts] = {"ts": ts, "open": o, "high": h, "low": l, "close": c, "complete": True}
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
            continue
    ordered = [parsed[k] for k in sorted(parsed)]
    tail = []
    for row in reversed(ordered):
        if tail:
            gap = tail[-1]["ts"] - row["ts"]
            old = datetime.fromtimestamp(row["ts"] / 1000, tz=timezone.utc)
            new = datetime.fromtimestamp(tail[-1]["ts"] / 1000, tz=timezone.utc)
            weekend = old.weekday() == 4 and new.weekday() == 6 and 36 * 3600000 <= gap <= 72 * 3600000
            if abs(gap - 900000) > 2000 and not weekend:
                break
        tail.append(row)
    return list(reversed(tail))


def _aggregate(ticks: list[tuple[int,float]], timeframe_ms: int, now_ms: int) -> list[dict[str,Any]]:
    buckets={}
    for ts,price in ticks:
        start=(ts//timeframe_ms)*timeframe_ms
        if start+timeframe_ms>now_ms:
            continue
        b=buckets.get(start)
        if b is None:
            buckets[start]=[price,price,price,price]
        else:
            b[1]=max(b[1],price); b[2]=min(b[2],price); b[3]=price
    return [{"ts":ts,"open":v[0],"high":v[1],"low":v[2],"close":v[3],"complete":True}
            for ts,v in sorted(buckets.items())]

def fetch_dukascopy_m15(*, days: int=14, now_ms: int|None=None,
                         client: Any|None=None) -> dict[str,list[dict[str,Any]]]:
    """Fetch up to 14 calendar days of ticks and compile real closed M15 bars."""
    if days < 7 or days > 30:
        raise ValueError("days must be between 7 and 30")
    now_ms=int(time.time()*1000) if now_ms is None else int(now_ms)
    end=datetime.fromtimestamp(now_ms/1000,tz=timezone.utc).date()
    start=end-timedelta(days=days)
    owns=client is None
    http=client or httpx.Client(timeout=20.0,follow_redirects=True)
    result={}
    try:
        for symbol in SYMBOLS:
            ticks=[]
            day=start
            while day<=end:
                dt=datetime(day.year,day.month,day.day,tzinfo=timezone.utc)
                try:
                    response=http.get(_daily_url(symbol,dt))
                    if response.status_code==200 and response.content:
                        ticks.extend(_decode_day(response.content,int(dt.timestamp()*1000)))
                    elif response.status_code not in (404,410):
                        response.raise_for_status()
                except httpx.HTTPStatusError as exc:
                    # One denied/rate-limited daily file must not abort the
                    # remaining days or prevent the other currency pair loading.
                    status = exc.response.status_code if exc.response is not None else 0
                    print(f"Dukascopy {symbol} {day.isoformat()} HTTP {status}; day skipped")
                except (httpx.TimeoutException, httpx.NetworkError, lzma.LZMAError,
                        ValueError, struct.error):
                    # Missing, transient, or malformed daily files are skipped;
                    # real candles from other days are still retained.
                    pass
                day+=timedelta(days=1)
            ticks.sort(key=lambda x:x[0])
            bars=_aggregate(ticks,900_000,now_ms)
            result[symbol] = _continuous_m15_tail(bars)
    finally:
        if owns:
            http.close()
    return result


def fetch_yahoo_m15(*, now_ms: int|None=None, client: Any|None=None) -> dict[str,list[dict[str,Any]]]:
    """Fetch 60 days of 15-minute FX history from Yahoo's chart endpoint (no key)."""
    now_ms=int(time.time()*1000) if now_ms is None else int(now_ms)
    owns=client is None
    http=client or httpx.Client(timeout=20.0,follow_redirects=True)
    headers={"User-Agent":"Mozilla/5.0 (compatible; EliaTrade/1.0; +https://finance.yahoo.com)",
             "Accept":"application/json"}
    result={}
    try:
        for symbol,ticker in (("EURUSD","EURUSD=X"),("GBPUSD","GBPUSD=X")):
            payload=None
            last_error=None
            for host in ("query1.finance.yahoo.com","query2.finance.yahoo.com"):
                try:
                    response=http.get(
                        f"https://{host}/v8/finance/chart/{ticker}",
                        params={"range":"60d","interval":"15m"},
                        headers=headers)
                    response.raise_for_status()
                    payload=response.json()
                    break
                except (httpx.HTTPError,ValueError) as exc:
                    last_error=type(exc).__name__
            if payload is None:
                result[symbol] = []
                continue
            chart=payload.get("chart") if isinstance(payload,dict) else None
            entries=(chart or {}).get("result") if isinstance(chart,dict) else None
            if not isinstance(entries,list) or not entries:
                result[symbol] = []
                continue
            item=entries[0]
            timestamps=item.get("timestamp") or []
            quote=(((item.get("indicators") or {}).get("quote") or [{}])[0])
            arrays=[quote.get(k) or [] for k in ("open","high","low","close")]
            bars=[]
            for i,stamp in enumerate(timestamps):
                if i>=min(map(len,arrays)): break
                values=[arrays[j][i] for j in range(4)]
                if any(v is None for v in values): continue
                try:
                    o,h,l,c=map(float,values); ts=int(stamp)*1000
                except (TypeError,ValueError,OverflowError): continue
                if ts<=0 or min(o,h,l,c)<=0 or h<max(o,l,c) or l>min(o,h,c): continue
                if ts+900000>now_ms: continue
                bars.append({"ts":ts,"open":o,"high":h,"low":l,"close":c,"complete":True})
            bars.sort(key=lambda x:x["ts"])
            # Keep partial pair data so the caller can supplement only that pair.
            result[symbol] = bars[-1200:]
    finally:
        if owns: http.close()
    return result
