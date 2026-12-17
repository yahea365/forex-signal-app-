"""Strict read-only client for the existing ELIA QUANT API."""
from __future__ import annotations
import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from typing import Callable, Any

class DataProviderError(RuntimeError):
    pass

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def _safe_open(request, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)

class EliaQuantReadOnlyClient:
    def __init__(self, base_url: str, token: str, timeout: float = 10.0,
                 opener: Callable | None = None, now_ms: Callable[[], int] | None = None):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.opener = opener or _safe_open
        self.now_ms = now_ms or (lambda: int(time.time() * 1000))
        parsed = urlsplit(self.base_url)
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
            raise ValueError("HTTPS is required for the ELIA QUANT read-only API.")
        if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Invalid base URL.")
        if not token:
            raise ValueError("Read-only token is required.")

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict:
        if path not in {"/api/market-candles", "/api/market-context"}:
            raise ValueError("Endpoint is not on the read-only allowlist.")
        url = self.base_url + path
        if params:
            url += "?" + urlencode(params)
        req = Request(url, headers={"Accept":"application/json", "X-Elia-Quant-Readonly":self.token}, method="GET")
        try:
            with self.opener(req, timeout=self.timeout) as response:
                raw = response.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise DataProviderError("Read-only response exceeded the size limit.")
                status = getattr(response, "status", 200)
                if status != 200:
                    raise DataProviderError(f"Read-only API returned HTTP {status}.")
                data = json.loads(raw.decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise DataProviderError(f"Read-only request failed ({type(exc).__name__}).") from None
        if not isinstance(data, dict):
            raise DataProviderError("Read-only API response must be a JSON object.")
        return data

    def candles(self, symbol: str, timeframe: str, limit: int = 300) -> dict:
        symbol = symbol.upper()
        timeframe = timeframe.upper()
        price_decimals = {"EURUSD": 5, "GBPUSD": 5, "USDJPY": 3}.get(symbol)
        if price_decimals is None:
            raise DataProviderError(f"{symbol} is not available from the verified read-only API.")
        if timeframe not in {"M5", "M15", "H1", "H4", "D1"}:
            raise ValueError("Unsupported timeframe.")
        data = self._get("/api/market-candles", {"symbol":symbol, "timeframe":timeframe})
        if data.get("symbol") != symbol or data.get("timeframe") != timeframe or data.get("valid") is not True:
            raise DataProviderError(f"Invalid or unavailable {symbol} {timeframe} candles.")
        rows = data.get("candles")
        if not isinstance(rows, list) or len(rows) < 30:
            raise DataProviderError(f"Insufficient {symbol} {timeframe} candle history.")
        clean=[]
        previous=0
        for row in rows:
            if not isinstance(row, dict):
                raise DataProviderError("Malformed candle row.")
            try:
                ts=int(row.get("ts", row.get("timestamp")))
                o,h,l,c=(float(row[k]) for k in ("open","high","low","close"))
            except (TypeError, ValueError, KeyError, OverflowError):
                raise DataProviderError("Malformed OHLC candle.") from None
            if (ts <= previous or ts <= 0 or min(o,h,l,c) <= 0
                    or h < max(o,l,c) or l > min(o,h,c)):
                raise DataProviderError("Candle chronology or OHLC integrity check failed.")
            if any(abs(value - round(value, price_decimals)) > 1e-8 for value in (o,h,l,c)):
                raise DataProviderError(f"{symbol} price precision does not match the verified quote convention.")
            if row.get("complete") is False:
                continue
            clean.append({"ts":ts,"open":o,"high":h,"low":l,"close":c,"complete":True})
            previous=ts
        if len(clean) < 30:
            raise DataProviderError("Insufficient closed candles after validation.")
        return {"symbol":symbol,"timeframe":timeframe,"candles":clean,"source":str(data.get("source") or "ELIA_QUANT_READ_ONLY"),"last_candle_at":clean[-1]["ts"]}

    def market_context(self) -> dict:
        # GET is read-only at the HTTP boundary; the existing endpoint refreshes its
        # cached external context internally. No POST/ingestion route is ever called.
        return self._get("/api/market-context")
