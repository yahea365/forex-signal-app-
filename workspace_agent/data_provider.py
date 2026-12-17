"""Read-only adapter for ELIA QUANT's validated market-candle and context APIs."""
from __future__ import annotations

import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from typing import Callable, Any


class DataProviderError(RuntimeError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _safe_open(request, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)


class EliaQuantReadOnlyClient:
    """GET-only client restricted to ELIA QUANT market candles and context."""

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
            raise ValueError("ELIA QUANT read-only service token is required.")

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict:
        if path not in {"/api/market-candles", "/api/market-context"}:
            raise ValueError("Endpoint is not on the ELIA QUANT read-only allowlist.")
        query = urlencode(params or {})
        url = self.base_url + path + (("?" + query) if query else "")
        req = Request(
            url,
            headers={"Accept": "application/json", "X-Elia-Quant-Readonly": self.token},
            method="GET",
        )
        try:
            with self.opener(req, timeout=self.timeout) as response:
                raw = response.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise DataProviderError("ELIA QUANT response exceeded the size limit.")
                status = getattr(response, "status", 200)
                if status != 200:
                    raise DataProviderError(f"ELIA QUANT API returned HTTP {status}.")
                data = json.loads(raw.decode("utf-8"))
        except HTTPError as exc:
            raise DataProviderError(f"ELIA QUANT request rejected (HTTP {exc.code}).") from None
        except (URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise DataProviderError(f"ELIA QUANT request failed ({type(exc).__name__}).") from None
        if not isinstance(data, dict):
            raise DataProviderError("ELIA QUANT response must be a JSON object.")
        if data.get("execution_enabled") is True:
            raise DataProviderError("ELIA QUANT read-only response unexpectedly enabled execution.")
        return data

    def candles(self, symbol: str, timeframe: str, limit: int = 300) -> dict:
        symbol = symbol.upper()
        timeframe = timeframe.upper()
        price_bounds = {"EURUSD": (0.5, 2.0), "GBPUSD": (0.5, 3.0), "USDJPY": (50.0, 300.0)}
        pip_size = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}.get(symbol)
        if pip_size is None:
            raise DataProviderError(f"{symbol} is not in the supported three-pair universe.")
        if timeframe not in {"M5", "M15", "H1", "H4", "D1"}:
            raise ValueError("Unsupported timeframe.")
        payload = self._get("/api/market-candles", {
            "symbol": symbol, "timeframe": timeframe,
            "limit": max(30, min(500, int(limit))),
        })
        if payload.get("valid") is not True or str(payload.get("symbol") or "").upper() != symbol:
            message = str(payload.get("message") or "No validated candle series was returned.")
            raise DataProviderError(message[:180])
        if str(payload.get("timeframe") or timeframe).upper() != timeframe:
            raise DataProviderError("ELIA QUANT returned a different timeframe.")
        rows = payload.get("candles")
        if not isinstance(rows, list) or len(rows) < 30:
            raise DataProviderError(f"Insufficient validated {symbol} {timeframe} candles.")
        clean = []
        previous = 0
        for row in rows[-max(30, min(500, int(limit))):]:
            if not isinstance(row, dict):
                raise DataProviderError("Malformed candle row.")
            try:
                ts = int(row.get("ts", row.get("timestamp")))
                o, h, low, close = (float(row[k]) for k in ("open", "high", "low", "close"))
            except (TypeError, ValueError, KeyError, OverflowError):
                raise DataProviderError("Malformed OHLC candle.") from None
            if (ts <= previous or ts <= 0 or min(o, h, low, close) <= 0
                    or h < max(o, low, close) or low > min(o, h, close)):
                raise DataProviderError("Candle chronology or OHLC integrity check failed.")
            lower, upper = price_bounds[symbol]
            if any(not lower <= value <= upper for value in (o, h, low, close)):
                raise DataProviderError(f"{symbol} price scale is outside its verified pip convention.")
            if row.get("complete") is False:
                continue
            clean.append({"ts": ts, "open": o, "high": h, "low": low,
                          "close": close, "complete": True})
            previous = ts
        if len(clean) < 30:
            raise DataProviderError("Insufficient closed candles after validation.")
        return {
            "symbol": symbol, "timeframe": timeframe, "candles": clean,
            "source": str(payload.get("source") or "ELIA_QUANT_VALIDATED_CANDLES"),
            "pip_size": pip_size, "last_candle_at": clean[-1]["ts"],
        }

    def market_context(self) -> dict:
        payload = self._get("/api/market-context")
        if payload.get("read_only") is not True:
            raise DataProviderError("ELIA QUANT market context did not confirm read-only mode.")
        dxy = payload.get("dxy") if isinstance(payload.get("dxy"), dict) else {}
        news_source = payload.get("news") if isinstance(payload.get("news"), dict) else {}
        events = news_source.get("events") if isinstance(news_source.get("events"), list) else []
        high_events = [
            event for event in events
            if isinstance(event, dict)
            and str(event.get("impact") or event.get("importance") or "").strip().upper() == "HIGH"
        ]
        news = {**news_source, "events": high_events, "filter": "HIGH_ONLY"}
        macro_source = payload.get("economic_indicators") if isinstance(payload.get("economic_indicators"), dict) else (
            payload.get("forex_calendar") if isinstance(payload.get("forex_calendar"), dict) else {}
        )
        macro_events = macro_source.get("events") if isinstance(macro_source.get("events"), list) else []
        high_macro = [
            event for event in macro_events
            if isinstance(event, dict)
            and str(event.get("impact") or event.get("importance") or "").strip().upper() == "HIGH"
        ]
        economic_indicators = {**macro_source, "events": high_macro, "filter": "HIGH_ONLY"}
        return {
            "dxy": dxy, "news": news, "economic_indicators": economic_indicators,
            "source": payload.get("source") or "ELIA_QUANT_MARKET_CONTEXT",
            "read_only": True, "execution_enabled": False,
        }
