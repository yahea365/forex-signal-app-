"""ELIA 98-only historical archive audit adapter.

Uses the same public Dukascopy archive URL and BI5 record format as the existing
ELIA QUANT provider, but keeps Bid/Ask decoding and coverage-ledger logic inside
the removable ELIA 98 package. It does not modify or replace ELIA QUANT's provider
or its live/shared market-data path. Archive retrieval time is not historical
market-data availability time.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import lzma
import time
from typing import Any
import httpx

from app.dukascopy_history_provider import _daily_url, POINT, RECORD, SYMBOLS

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


