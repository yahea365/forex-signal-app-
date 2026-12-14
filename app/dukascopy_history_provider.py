"""Dukascopy historical tick downloader and closed M15 candle builder.

Uses Dukascopy's public daily .bi5 files; no API key and no synthetic bars.
Only closed candles are returned. This module is read-only and never places orders.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
import hashlib, lzma, struct, time
from typing import Any
import httpx

BASE = "https://datafeed.dukascopy.com/datafeed"
SYMBOLS = ("EURUSD", "GBPUSD", "USDJPY")
RECORD = struct.Struct(">IIIff")
POINT = 100000

def _daily_url(symbol: str, day: datetime) -> str:
    return f"{BASE}/{symbol}/{day.year}/{day.month-1:02d}/{day.day:02d}_ticks.bi5"

def _decode_day(payload: bytes, day_start_ms: int, point: int = POINT) -> list[tuple[int,float]]:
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
        out.append((day_start_ms+ms, (ask+bid)/(2.0*point)))
    return out

def _decode_day_bid_ask(
    payload: bytes, day_start_ms: int, *, point: int = POINT,
    symbol: str = "EURUSD",
) -> list[dict[str, Any]]:
    """Decode raw historical bid/ask ticks without collapsing to midpoint.

    Archive event time is known; historical system-availability time is not.
    Consumers must not substitute event time for availability time.
    """
    if not payload:
        return []
    raw = lzma.decompress(payload)
    if len(raw) % RECORD.size:
        raise ValueError("invalid Dukascopy BI5 record length")
    out = []
    for index, offset in enumerate(range(0, len(raw), RECORD.size)):
        ms, ask_raw, bid_raw, ask_volume, bid_volume = RECORD.unpack_from(raw, offset)
        if ask_raw <= 0 or bid_raw <= 0 or ask_raw < bid_raw:
            continue
        out.append({
            "tick_id": f"dukascopy:{symbol}:{day_start_ms}:{index}",
            "symbol": symbol,
            "event_ts_ms": day_start_ms + ms,
            "bid": bid_raw / point,
            "ask": ask_raw / point,
            "bid_volume": float(bid_volume),
            "ask_volume": float(ask_volume),
            "source": "Dukascopy BI5 historical tick",
            "availability_ts_ms": None,
            "availability_status": "UNKNOWN_ARCHIVE_RETRIEVAL_TIME",
        })
    return out


def iter_dukascopy_archive_days(
    *,
    symbols: tuple[str, ...] = ("EURUSD", "GBPUSD"),
    days: int = 1,
    now_ms: int | None = None,
    client: Any | None = None,
):
    """Yield one auditable result per requested symbol/day, including empty/missing days.

    A 404/410 is recorded as an absent archive day. A 200 response with no bytes
    is recorded as EMPTY. Network failures abort the iterator so partial samples
    cannot be mistaken for complete datasets.
    """
    if days < 1 or days > 45:
        raise ValueError("days must be between 1 and 45")
    selected = tuple(str(symbol).upper() for symbol in symbols)
    if not selected or any(symbol not in SYMBOLS for symbol in selected):
        raise ValueError("unsupported symbol")
    now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    end = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).date()
    start = end - timedelta(days=days - 1)
    owns = client is None
    http = client or httpx.Client(timeout=20.0, follow_redirects=True)
    try:
        for symbol in selected:
            point = 1000 if symbol.endswith("JPY") else POINT
            day = start
            while day <= end:
                dt = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
                archive_url = _daily_url(symbol, dt)
                try:
                    response = http.get(archive_url)
                    retrieved_at_ms = int(time.time() * 1000)
                    status = int(response.status_code)
                    if status in (404, 410):
                        yield {
                            "symbol": symbol, "archive_date_utc": day.isoformat(),
                            "archive_url": archive_url, "http_status": status,
                            "archive_status": "NOT_FOUND", "retrieved_at_ms": retrieved_at_ms,
                            "payload_sha256": None, "etag": None, "last_modified": None,
                            "ticks": [],
                        }
                    elif status == 200 and not response.content:
                        yield {
                            "symbol": symbol, "archive_date_utc": day.isoformat(),
                            "archive_url": archive_url, "http_status": status,
                            "archive_status": "EMPTY", "retrieved_at_ms": retrieved_at_ms,
                            "payload_sha256": hashlib.sha256(b"").hexdigest(),
                            "etag": response.headers.get("ETag") if hasattr(response, "headers") else None,
                            "last_modified": response.headers.get("Last-Modified") if hasattr(response, "headers") else None,
                            "ticks": [],
                        }
                    else:
                        response.raise_for_status()
                        payload_sha256 = hashlib.sha256(response.content).hexdigest()
                        ticks = _decode_day_bid_ask(
                            response.content, int(dt.timestamp() * 1000),
                            point=point, symbol=symbol,
                        ) if status == 200 else []
                        ticks.sort(key=lambda tick: (tick["event_ts_ms"], tick["tick_id"]))
                        valid_ticks = []
                        for tick in ticks:
                            if tick["event_ts_ms"] <= now_ms:
                                tick["archive_date_utc"] = day.isoformat()
                                tick["archive_url"] = archive_url
                                tick["archive_http_status"] = status
                                tick["archive_retrieved_at_ms"] = retrieved_at_ms
                                tick["archive_payload_sha256"] = payload_sha256
                                tick["archive_etag"] = response.headers.get("ETag") if hasattr(response, "headers") else None
                                tick["archive_last_modified"] = response.headers.get("Last-Modified") if hasattr(response, "headers") else None
                                valid_ticks.append(tick)
                        yield {
                            "symbol": symbol, "archive_date_utc": day.isoformat(),
                            "archive_url": archive_url, "http_status": status,
                            "archive_status": "DOWNLOADED",
                            "eligible_tick_count": len(valid_ticks),
                            "retrieved_at_ms": retrieved_at_ms,
                            "payload_sha256": payload_sha256,
                            "etag": response.headers.get("ETag") if hasattr(response, "headers") else None,
                            "last_modified": response.headers.get("Last-Modified") if hasattr(response, "headers") else None,
                            "ticks": valid_ticks,
                        }
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    raise RuntimeError("DUKASCOPY_ARCHIVE_DAY_FETCH_FAILED") from exc
                day += timedelta(days=1)
    finally:
        if owns:
            http.close()


def iter_dukascopy_bid_ask_ticks(
    *,
    symbols: tuple[str, ...] = ("EURUSD", "GBPUSD"),
    days: int = 1,
    now_ms: int | None = None,
    client: Any | None = None,
):
    """Yield real archived bid/ask ticks day-by-day with bounded memory.

    Use iter_dukascopy_archive_days when the complete day-level retrieval ledger
    is required. This compatibility iterator yields only tick rows.
    """
    for archive_day in iter_dukascopy_archive_days(
        symbols=symbols, days=days, now_ms=now_ms, client=client
    ):
        for tick in archive_day["ticks"]:
            yield tick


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


def _continuous_m5_tail(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return only the latest uninterrupted sequence of genuine closed M5 candles."""
    parsed = {}
    for row in rows or []:
        try:
            ts = int(row.get("ts", row.get("timestamp")))
            o, h, low, c = (float(row[k]) for k in ("open", "high", "low", "close"))
            if ts > 0 and min(o, h, low, c) > 0 and h >= max(o, low, c) and low <= min(o, c):
                parsed[ts] = {"ts": ts, "open": o, "high": h, "low": low,
                              "close": c, "complete": True}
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
            if abs(gap - 300000) > 2000 and not weekend:
                break
        tail.append(row)
    return list(reversed(tail))[-1200:]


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
    """Fetch up to 45 days of ticks with bounded per-day memory usage.

    Aggregate each downloaded day immediately instead of retaining every tick
    from the full 45-day window. This keeps the staging API below its 1 GiB
    runtime memory ceiling while preserving real tick-derived OHLC candles.
    """
    if days < 7 or days > 45:
        raise ValueError("days must be between 7 and 45")
    now_ms=int(time.time()*1000) if now_ms is None else int(now_ms)
    end=datetime.fromtimestamp(now_ms/1000,tz=timezone.utc).date()
    start=end-timedelta(days=days)
    owns=client is None
    http=client or httpx.Client(timeout=20.0,follow_redirects=True)
    result={}
    try:
        for symbol in SYMBOLS:
            bars_by_ts: dict[int,dict[str,Any]] = {}
            day=start
            while day<=end:
                dt=datetime(day.year,day.month,day.day,tzinfo=timezone.utc)
                try:
                    response=http.get(_daily_url(symbol,dt))
                    if response.status_code==200 and response.content:
                        daily_ticks=_decode_day(
                            response.content,int(dt.timestamp()*1000),
                            point=1000 if symbol.endswith("JPY") else POINT)
                        daily_ticks.sort(key=lambda x:x[0])
                        for bar in _aggregate(daily_ticks,900_000,now_ms):
                            previous=bars_by_ts.get(bar["ts"])
                            if previous is None:
                                bars_by_ts[bar["ts"]]=bar
                            else:
                                previous["high"]=max(previous["high"],bar["high"])
                                previous["low"]=min(previous["low"],bar["low"])
                                previous["close"]=bar["close"]
                    elif response.status_code not in (404,410):
                        response.raise_for_status()
                except (httpx.TimeoutException,httpx.NetworkError):
                    # A missing day is not fabricated; remaining days still get a chance.
                    pass
                day+=timedelta(days=1)
            result[symbol] = _continuous_m15_tail(
                [bars_by_ts[k] for k in sorted(bars_by_ts)])
    finally:
        if owns:
            http.close()
    return result

def fetch_dukascopy_m5(*, days: int=3, symbols: tuple[str, ...]=("USDJPY",),
                       now_ms: int|None=None, client: Any|None=None) -> dict[str,list[dict[str,Any]]]:
    """Fetch genuine Dukascopy ticks and compile closed M5 midpoint candles.

    This is a separate, short-window feed for the USDJPY scalp/news-reaction
    path. It never resamples M15 candles or manufactures missing M5 intervals.
    """
    if days < 1 or days > 7:
        raise ValueError("days must be between 1 and 7")
    selected = tuple(str(s).upper() for s in symbols)
    if not selected or any(s not in SYMBOLS for s in selected):
        raise ValueError("unsupported symbol")
    now_ms=int(time.time()*1000) if now_ms is None else int(now_ms)
    end=datetime.fromtimestamp(now_ms/1000,tz=timezone.utc).date()
    start=end-timedelta(days=days-1)
    owns=client is None
    http=client or httpx.Client(timeout=20.0,follow_redirects=True)
    result={}
    try:
        for symbol in selected:
            ticks=[]
            day=start
            while day<=end:
                dt=datetime(day.year,day.month,day.day,tzinfo=timezone.utc)
                try:
                    response=http.get(_daily_url(symbol,dt))
                    if response.status_code==200 and response.content:
                        ticks.extend(_decode_day(response.content,int(dt.timestamp()*1000),
                                                  point=1000 if symbol.endswith("JPY") else POINT))
                    elif response.status_code not in (404,410):
                        response.raise_for_status()
                except (httpx.TimeoutException,httpx.NetworkError):
                    pass
                day+=timedelta(days=1)
            ticks.sort(key=lambda x:x[0])
            result[symbol]=_continuous_m5_tail(_aggregate(ticks,300_000,now_ms))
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
