"""Optional keyless DXY quote adapter. A provider timestamp is mandatory; no synthetic freshness."""
from __future__ import annotations
from datetime import datetime
from typing import Any
import time
import httpx

URL = "https://biquote.io/api/DXY"

def _timestamp(value: Any) -> int | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        n = int(value)
        return n if n > 10_000_000_000 else n * 1000
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                return None
            return int(dt.timestamp() * 1000)
        except ValueError:
            return None
    return None

class BiQuoteDxyClient:
    def __init__(self, http_client: Any | None = None, timeout: float = 7.0):
        self.http = http_client or httpx.Client(timeout=timeout)
        self.owns_http = http_client is None
        self.timeout = timeout
        self.last_status = "not_started"
        self.last_success_ms = None

    def fetch(self, now_ms: int | None = None) -> dict[str, Any]:
        now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
        try:
            response = self.http.get(URL, timeout=self.timeout, headers={"Accept":"application/json"})
            if response.status_code != 200:
                self.last_status = f"http_{response.status_code}"
                return self._unknown("پاسخ منبع DXY ناموفق بود")
            body = response.json()
            if not isinstance(body, dict):
                self.last_status = "invalid_payload"
                return self._unknown("ساختار پاسخ DXY نامعتبر است")
            value = float(body.get("mid"))
            ts = _timestamp(body.get("timestamp") or body.get("lastQuoteAt") or body.get("ts") or body.get("updatedAt"))
            quote_age = body.get("quoteAgeSeconds")
            market_open = body.get("marketState") == "open"
            provider_stale = body.get("stale") is True
            if provider_stale or not market_open or (isinstance(quote_age, (int, float)) and quote_age > 3600):
                self.last_status = "provider_stale_or_closed"
                return self._unknown("بازار DXY بسته یا آخرین قیمت قدیمی است")
            change = float(body.get("dayDiffPercent"))
            if not (value > 0 and ts is not None and 0 <= now_ms-ts <= 60*60_000):
                self.last_status = "stale_or_missing_timestamp"
                return self._unknown("قیمت DXY فاقد زمان معتبر یا تازه است")
            if not (-100 < change < 100):
                self.last_status = "invalid_change"
                return self._unknown("تغییر روزانه DXY نامعتبر است")
            trend = "BUY" if change > 0.02 else "SELL" if change < -0.02 else "NEUTRAL"
            self.last_status = "received"
            self.last_success_ms = now_ms
            return {"status":"valid","trend":trend,"value":value,"timeframe":"D1",
                    "method":"BiQuote DXY daily change; threshold 0.02%","ts":ts,
                    "source":"BiQuote DXY","day_change_percent":change,
                    "reason":"قیمت شاخص دلار از منبع مستقل دریافت شد"}
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            self.last_status = "network_or_payload_error"
            return self._unknown("دریافت یا اعتبارسنجی DXY ناموفق بود")

    def _unknown(self, reason: str) -> dict[str, Any]:
        return {"status":"unknown","trend":"UNKNOWN","value":None,"timeframe":"D1",
                "method":"BiQuote DXY daily change","ts":None,"source":"BiQuote DXY","reason":reason}

    def fetch_candles(self, interval: str = "1h", limit: int = 168) -> dict[str, Any]:
        """Fetch real, closed DXY OHLC bars from BiQuote; never synthesize candles."""
        allowed = {"5m", "15m", "1h", "4h", "1d"}
        if interval not in allowed:
            raise ValueError("Unsupported DXY candle interval")
        limit = max(22, min(int(limit), 500))
        response = self.http.get(
            URL + "/ohlc",
            params={"interval": interval, "limit": limit},
            timeout=self.timeout,
            headers={"Accept": "application/json"},
        )
        response.raise_for_status()
        body = response.json()
        raw = body.get("bars") if isinstance(body, dict) else None
        if not isinstance(raw, list):
            raise ValueError("Invalid BiQuote DXY OHLC payload")
        candles = []
        for row in raw:
            if not isinstance(row, dict) or row.get("isOpen") is True:
                continue
            ts = _timestamp(row.get("openTime"))
            try:
                o, h, low, c = (float(row[k]) for k in ("open", "high", "low", "close"))
            except (KeyError, TypeError, ValueError):
                continue
            if ts is None or not (0 < low <= min(o, c) <= max(o, c) <= h):
                continue
            candles.append({"ts": ts, "open": o, "high": h, "low": low, "close": c})
        candles.sort(key=lambda item: item["ts"])
        return {"valid": len(candles) >= 22, "symbol": "DXY", "timeframe": interval.upper(),
                "source": "BiQuote OHLC", "candles": candles[-limit:],
                "count": len(candles), "message": None if len(candles) >= 22 else
                "تاریخچه بسته DXY کمتر از ۲۲ کندل معتبر است."}

    def status(self) -> dict[str, Any]:
        return {"provider":"BiQuote DXY","configured":True,"status":self.last_status,
                "last_success_ms":self.last_success_ms,"api_key_exposed":False}

    def close(self):
        if self.owns_http:
            self.http.close()
