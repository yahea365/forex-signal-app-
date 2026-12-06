#!/usr/bin/env python3
"""Tiingo FX REST adapter (experimental, no order execution).

Fetches only Tiingo FX quotes and historical OHLC bars. It deliberately does
NOT invent DXY/news context; those fields remain unavailable until independent
providers are connected. Token is read from TIINGO_API_TOKEN and is never logged.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
import math
import os
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "https://api.tiingo.com/tiingo/fx"
SYMBOLS = {"EURUSD": "eurusd", "GBPUSD": "gbpusd"}
SOURCE = "Tiingo FX REST (beta)"
TIMEFRAME_MS = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000,
                "H4": 14_400_000, "D1": 86_400_000}


class TiingoError(RuntimeError):
    pass


def _parse_time(value: Any) -> int:
    if not isinstance(value, str) or not value.strip():
        raise TiingoError("timestamp missing or not a string")
    raw = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        try:
            dt = parsedate_to_datetime(raw)
        except (TypeError, ValueError) as exc:
            raise TiingoError("unrecognized timestamp format") from exc
    if dt.tzinfo is None:
        raise TiingoError("timestamp has no timezone")
    return int(dt.astimezone(timezone.utc).timestamp() * 1000)


def _http_json(url: str, token: str, timeout: float = 12.0) -> Any:
    req = Request(url, headers={
        "Authorization": f"Token {token}",
        "Accept": "application/json",
        "User-Agent": "FX-Market-Analyst/0.1",
    })
    try:
        with urlopen(req, timeout=timeout) as response:
            if response.status != 200:
                raise TiingoError(f"Tiingo HTTP status {response.status}")
            raw = response.read(8 * 1024 * 1024 + 1)
    except HTTPError as exc:
        # Never include request headers or token in the surfaced error.
        raise TiingoError(f"Tiingo HTTP error {exc.code}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise TiingoError(f"Tiingo connection failed: {type(exc).__name__}") from exc
    if len(raw) > 8 * 1024 * 1024:
        raise TiingoError("Tiingo response exceeded 8 MiB safety limit")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TiingoError("Tiingo returned invalid JSON") from exc


def _finite_positive(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise TiingoError(f"{label} is missing or invalid") from exc
    if not math.isfinite(number) or number <= 0:
        raise TiingoError(f"{label} must be finite and positive")
    return number


def fetch_quotes(token: str) -> dict[str, dict[str, Any]]:
    """Fetch one top-of-book response for both supported pairs."""
    url = f"{BASE}/top?{urlencode({'tickers': ','.join(SYMBOLS.values())})}"
    payload = _http_json(url, token)
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        raise TiingoError("unexpected quote response shape")
    by_ticker = {str(row.get("ticker", "")).lower(): row
                 for row in payload if isinstance(row, dict)}
    result: dict[str, dict[str, Any]] = {}
    for symbol, ticker in SYMBOLS.items():
        row = by_ticker.get(ticker)
        if row is None:
            raise TiingoError(f"quote missing for {symbol}")
        bid = _finite_positive(row.get("bidPrice"), f"{symbol} bid")
        ask = _finite_positive(row.get("askPrice"), f"{symbol} ask")
        if ask < bid:
            raise TiingoError(f"crossed quote for {symbol}")
        result[symbol] = {
            "bid": bid,
            "ask": ask,
            "ts": _parse_time(row.get("quoteTimestamp")),
            "source": SOURCE,
        }
    return result


def _fetch_bars(token: str, ticker: str, resample: str,
                start_date: str, end_date: str) -> list[dict[str, Any]]:
    params = {"startDate": start_date, "endDate": end_date,
              "resampleFreq": resample, "format": "json"}
    url = f"{BASE}/{ticker}/prices?{urlencode(params)}"
    payload = _http_json(url, token)
    if not isinstance(payload, list):
        raise TiingoError(f"unexpected {ticker} {resample} candle response")
    rows = []
    for raw in payload:
        if not isinstance(raw, dict):
            continue
        ts = _parse_time(raw.get("date"))
        values = {key: _finite_positive(raw.get(key), f"{ticker} {key}")
                  for key in ("open", "high", "low", "close")}
        o, h, l, c = values["open"], values["high"], values["low"], values["close"]
        if h < max(o, c, l) or l > min(o, c, h):
            raise TiingoError(f"invalid OHLC relationship for {ticker}")
        rows.append({"ts": ts, **values})
    rows.sort(key=lambda row: row["ts"])
    if len({r["ts"] for r in rows}) != len(rows):
        raise TiingoError(f"duplicate candle timestamps for {ticker} {resample}")
    return rows


def _aggregate(rows: list[dict[str, Any]], source_tf: str,
               target_tf: str, now_ms: int) -> list[dict[str, Any]]:
    """Aggregate only full, contiguous UTC-aligned candles; never fill gaps."""
    src_ms, dst_ms = TIMEFRAME_MS[source_tf], TIMEFRAME_MS[target_tf]
    if dst_ms < src_ms or dst_ms % src_ms:
        raise TiingoError("unsupported timeframe aggregation")
    count = dst_ms // src_ms
    buckets: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        bucket = (row["ts"] // dst_ms) * dst_ms
        buckets.setdefault(bucket, []).append(row)
    result = []
    for bucket, group in sorted(buckets.items()):
        group.sort(key=lambda x: x["ts"])
        if len(group) != count:
            continue
        expected = [bucket + i * src_ms for i in range(count)]
        if [r["ts"] for r in group] != expected:
            continue
        if bucket + dst_ms > now_ms:
            continue
        result.append({
            "ts": bucket,
            "open": group[0]["open"],
            "high": max(r["high"] for r in group),
            "low": min(r["low"] for r in group),
            "close": group[-1]["close"],
            "complete": True,
        })
    return result


def _normalize_direct(rows: list[dict[str, Any]], tf: str,
                      now_ms: int) -> list[dict[str, Any]]:
    duration = TIMEFRAME_MS[tf]
    normalized = []
    for row in rows:
        complete = row["ts"] + duration <= now_ms
        normalized.append({**row, "complete": complete})
    return normalized


def build_snapshot(token: str, now_ms: int | None = None,
                   history_days_m5: int = 35,
                   history_days_d1: int = 180) -> dict[str, Any]:
    """Fetch Tiingo FX quote/M5/D1 data and return a deliberately incomplete snapshot.

    DXY and news are explicitly UNKNOWN; this snapshot therefore remains WAIT
    until separate trusted context providers are connected.
    """
    if not token or not token.strip():
        raise TiingoError("TIINGO_API_TOKEN is not configured")
    now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
    m5_start = (now - timedelta(days=history_days_m5)).date().isoformat()
    d1_start = (now - timedelta(days=history_days_d1)).date().isoformat()
    end_date = (now + timedelta(days=1)).date().isoformat()

    quotes = fetch_quotes(token)
    bars: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for symbol, ticker in SYMBOLS.items():
        m5_raw = _fetch_bars(token, ticker, "5min", m5_start, end_date)
        d1_raw = _fetch_bars(token, ticker, "1day", d1_start, end_date)
        m5 = _normalize_direct(m5_raw, "M5", now_ms)
        bars[symbol] = {
            "M5": m5,
            "M15": _aggregate(m5_raw, "M5", "M15", now_ms),
            "H1": _aggregate(m5_raw, "M5", "H1", now_ms),
            "H4": _aggregate(m5_raw, "M5", "H4", now_ms),
            "D1": _normalize_direct(d1_raw, "D1", now_ms),
        }
    return {
        "quotes": quotes,
        "dxy": {"trend": "UNKNOWN", "ts": None, "source": None},
        "news": {"status": "unknown", "checked_at": None, "source": None},
        "bars": bars,
        "provider_status": {
            "quotes": "received",
            "candles": "received",
            "dxy": "not_connected",
            "news": "not_connected",
            "complete_for_signals": False,
            "note": "Tiingo FX data only; DXY/news are intentionally unavailable.",
        },
    }


def main() -> int:
    token = os.environ.get("TIINGO_API_TOKEN", "")
    try:
        snapshot = build_snapshot(token)
    except TiingoError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(snapshot, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def websocket_subscribe_message(token: str) -> dict[str, Any]:
    """Return the documented FX subscription envelope; caller owns the socket."""
    if not token or not token.strip():
        raise TiingoError("TIINGO_API_TOKEN is not configured")
    return {
        "eventName": "subscribe",
        "eventData": {"authToken": token, "service": "fx", "thresholdLevel": 5},
    }


def parse_websocket_message(message: str | bytes) -> dict[str, dict[str, Any]]:
    """Decode FX top-of-book Q updates into normalized quotes.

    Tiingo's documented compact Q array is:
    ["Q", ticker, ISO timestamp, bidSize, bidPrice, midPrice, askSize, askPrice].
    Non-quote packets, heartbeats, and unrelated symbols are ignored.
    """
    try:
        obj = json.loads(message)
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TiingoError("invalid Tiingo FX websocket JSON") from exc
    if not isinstance(obj, dict) or obj.get("service") != "fx" or obj.get("messageType") != "A":
        return {}
    data = obj.get("data")
    if not isinstance(data, list) or len(data) < 8 or data[0] != "Q":
        return {}
    ticker = str(data[1]).lower()
    symbol = next((s for s, t in SYMBOLS.items() if t == ticker), None)
    if symbol is None:
        return {}
    bid = _finite_positive(data[4], f"{symbol} bid")
    ask = _finite_positive(data[7], f"{symbol} ask")
    if ask < bid:
        raise TiingoError(f"crossed websocket quote for {symbol}")
    return {symbol: {"bid": bid, "ask": ask, "ts": _parse_time(data[2]), "source": "Tiingo FX WebSocket (beta)"}}
