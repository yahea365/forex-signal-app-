"""Read-only BiQuote market feed used by ELIA QUANT, adapted for ELIA 98.

ELIA 98 talks directly to the same public provider endpoints. It has no
runtime dependency on the deleted ELIA TRADE application, no JForex account,
and no order/execution functionality. Missing or invalid data remains WAIT.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from hashlib import sha256
from typing import Any
import time

import httpx

BASE = "https://biquote.io"
SYMBOLS = ("EURUSD", "GBPUSD")
FRAMES = {
    "M5": ("5m", 300_000),
    "M15": ("15m", 900_000),
    "H1": ("1h", 3_600_000),
    "H4": ("4h", 14_400_000),
    "D1": ("1d", 86_400_000),
}
COUNTRIES = "US,EU,GB,DE,FR,IT,ES,IE,NL,BE,AT,PT,GR,FI"
CURRENCIES = {"USD", "EUR", "GBP"}
COUNTRY_CURRENCY = {
    "US": "USD", "EU": "EUR", "EMU": "EUR", "EA": "EUR", "EZ": "EUR",
    "GB": "GBP", "DE": "EUR", "FR": "EUR", "IT": "EUR", "ES": "EUR",
    "IE": "EUR", "NL": "EUR", "BE": "EUR", "AT": "EUR", "PT": "EUR",
    "GR": "EUR", "FI": "EUR", "LU": "EUR", "CY": "EUR", "MT": "EUR",
    "SI": "EUR", "SK": "EUR", "EE": "EUR", "LV": "EUR", "LT": "EUR",
}


class MarketDataError(RuntimeError):
    """Raised when required live FX quotes cannot be safely validated."""


def _timestamp(value: Any) -> int | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = int(value)
        return number if number >= 100_000_000_000 else number * 1000
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                return None
            return int(parsed.astimezone(timezone.utc).timestamp() * 1000)
        except ValueError:
            return None
    return None


def _ema(values: list[float], period: int) -> float:
    alpha = 2.0 / (period + 1.0)
    result = values[0]
    for value in values[1:]:
        result = value * alpha + result * (1.0 - alpha)
    return result


class BiQuoteMarketData:
    """Direct, read-only adapter for the BiQuote endpoints used by ELIA QUANT."""

    def __init__(
        self,
        http_client: Any | None = None,
        timeout_seconds: float = 7.0,
        max_quote_age_ms: int = 10_000,
    ):
        self.http = http_client or httpx.Client(timeout=timeout_seconds)
        self.owns_http = http_client is None
        self.timeout_seconds = timeout_seconds
        self.max_quote_age_ms = max_quote_age_ms
        self.last_report: dict[str, Any] = {
            "state": "not_checked",
            "provider": "BiQuote",
            "quotes": {},
            "candles": {},
            "dxy": "not_checked",
            "news": "not_checked",
        }
        self.last_success_ms: int | None = None

    @property
    def configured(self) -> bool:
        # Public BiQuote endpoints do not require a user Dukascopy/JForex account.
        return True

    def _get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        try:
            response = self.http.get(
                url,
                params=params,
                headers={"Accept": "application/json"},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise MarketDataError("BiQuote request failed or returned invalid JSON.") from exc

    @staticmethod
    def validate_quote(
        symbol: str, payload: Any, *, now_ms: int, max_age_ms: int = 10_000
    ) -> dict[str, Any]:
        if symbol not in SYMBOLS or not isinstance(payload, dict):
            raise MarketDataError("Unexpected symbol or quote payload.")
        stamp = _timestamp(payload.get("timestamp") or payload.get("lastQuoteAt"))
        try:
            bid, ask = float(payload.get("bid")), float(payload.get("ask"))
        except (TypeError, ValueError, OverflowError) as exc:
            raise MarketDataError(f"{symbol} Bid/Ask is invalid.") from exc
        source = str(payload.get("source") or "").strip()
        spread_pips = (ask - bid) / 0.0001 if ask >= bid > 0 else float("inf")
        max_spread_pips = 0.8 if symbol == "EURUSD" else 1.2
        if (
            stamp is None
            or bid <= 0
            or ask < bid
            or spread_pips > max_spread_pips
            or payload.get("stale") is True
            or payload.get("marketState") != "open"
            or not 0 <= now_ms - stamp <= max_age_ms
            or not source
        ):
            raise MarketDataError(f"{symbol} quote is stale, closed, unattributed, or has excessive spread.")
        return {
            "bid": bid,
            "ask": ask,
            "ts": stamp,
            "source": "BiQuote:" + source,
            "provider": "BiQuote",
            "market_state": "open",
            "spread_pips": round(spread_pips, 3),
        }

    @staticmethod
    def validate_bars(
        symbol: str, timeframe: str, payload: Any, *, now_ms: int
    ) -> list[dict[str, Any]]:
        if symbol not in SYMBOLS or timeframe not in FRAMES or not isinstance(payload, dict):
            raise MarketDataError("Unexpected OHLC payload.")
        interval, duration = FRAMES[timeframe]
        rows = payload.get("bars")
        if not isinstance(rows, list):
            raise MarketDataError(f"{symbol} {timeframe} bars are missing.")
        cleaned: dict[int, dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict) or row.get("isOpen") is True or row.get("complete") is False:
                continue
            stamp = _timestamp(row.get("openTime") or row.get("timestamp") or row.get("ts"))
            try:
                open_, high, low, close = (
                    float(row[key]) for key in ("open", "high", "low", "close")
                )
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if (
                stamp is None
                or stamp + duration > now_ms
                or not (0 < low <= min(open_, close) <= max(open_, close) <= high)
            ):
                continue
            cleaned[stamp] = {
                "ts": stamp,
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "complete": True,
                "source": "BiQuote OHLC",
            }
        result = [cleaned[key] for key in sorted(cleaned)]
        if len(result) < 60:
            raise MarketDataError(
                f"{symbol} {timeframe} has fewer than 60 valid closed candles."
            )
        # Reject stale histories and large internal gaps. A technically valid but
        # old OHLC series must never be treated as a live signal snapshot.
        last_closed_ms = result[-1]["ts"] + duration
        if not 0 <= now_ms - last_closed_ms <= max(3 * duration, 900_000):
            raise MarketDataError(f"{symbol} {timeframe} latest closed candle is stale.")
        recent = result[-60:]
        for previous, current in zip(recent, recent[1:]):
            delta = current["ts"] - previous["ts"]
            previous_day = datetime.fromtimestamp(previous["ts"] / 1000, timezone.utc).weekday()
            current_day = datetime.fromtimestamp(current["ts"] / 1000, timezone.utc).weekday()
            normal_gap = delta <= 3 * duration
            weekend_gap = (
                previous_day == 4 and current_day in (6, 0)
                and delta <= 72 * 3_600_000 + duration
            )
            if delta <= 0 or not (normal_gap or weekend_gap):
                raise MarketDataError(f"{symbol} {timeframe} candle sequence has a gap or duplicate.")
        return result[-200:]

    def fetch_quotes(self, now_ms: int | None = None) -> dict[str, Any]:
        """Refresh only the two live quotes; used by the dashboard's five-second status poll."""
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        quotes: dict[str, Any] = {}
        report: dict[str, Any] = {}
        for symbol in SYMBOLS:
            try:
                raw = self._get_json(BASE + f"/api/{symbol}", {"allowStale": "false"})
                quote = self.validate_quote(symbol, raw, now_ms=now,
                                            max_age_ms=self.max_quote_age_ms)
                quotes[symbol] = quote
                report[symbol] = {"state": "FRESH", "age_ms": now - quote["ts"],
                                  "spread_pips": quote["spread_pips"],
                                  "source": quote["source"]}
            except MarketDataError as exc:
                report[symbol] = {"state": "UNAVAILABLE", "reason": str(exc)}
        self.last_report["quotes"] = report
        candle_report = self.last_report.get("candles") or {}
        candle_ready = all(
            int((((candle_report.get(symbol) or {}).get(frame) or {}).get("count")) or 0) >= 60
            for symbol in SYMBOLS for frame in FRAMES
        )
        quotes_ready = all(report.get(symbol, {}).get("state") == "FRESH" for symbol in SYMBOLS)
        self.last_report["state"] = ("READY" if quotes_ready and candle_ready else
                                     "PARTIAL" if quotes_ready or candle_report else "WAIT")
        if quotes_ready and candle_ready:
            identity_parts = [str(now)]
            identity_parts.extend(str(report[symbol].get("source")) + ":" +
                                  str(report[symbol].get("age_ms")) for symbol in SYMBOLS)
            for symbol in SYMBOLS:
                for frame in sorted(FRAMES):
                    identity_parts.append(str((((candle_report.get(symbol) or {}).get(frame) or {}).get("last_bar_ts"))))
            self.last_report["snapshot_id"] = sha256(("BiQuote|" + "|".join(identity_parts)).encode()).hexdigest()[:24]
        else:
            self.last_report["snapshot_id"] = None
        self.last_success_ms = now if quotes_ready else self.last_success_ms
        return quotes

    def fetch_candles(self, symbol: str, timeframe: str,
                      now_ms: int | None = None) -> list[dict[str, Any]]:
        """Fetch one validated, closed BiQuote OHLC series for chart/structure views."""
        symbol = str(symbol).upper()
        timeframe = str(timeframe).upper()
        if symbol not in SYMBOLS or timeframe not in FRAMES:
            raise MarketDataError("Unsupported symbol or timeframe.")
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        interval, _duration = FRAMES[timeframe]
        payload = self._get_json(
            BASE + f"/api/{symbol}/ohlc",
            {"interval": interval, "limit": 200},
        )
        candles = self.validate_bars(symbol, timeframe, payload, now_ms=now)
        self.last_report.setdefault("candles", {}).setdefault(symbol, {})[timeframe] = {
            "state": "READY", "count": len(candles),
            "last_bar_ts": candles[-1]["ts"], "source": "BiQuote OHLC",
        }
        self.last_report["state"] = "PARTIAL" if self.last_report.get("state") == "not_checked" else self.last_report.get("state", "PARTIAL")
        return candles

    def _fetch_dxy(self, now_ms: int) -> dict[str, Any]:
        tick = self._get_json(BASE + "/api/DXY", {"allowStale": "false"})
        if not isinstance(tick, dict):
            raise MarketDataError("DXY quote payload is invalid.")
        stamp = _timestamp(tick.get("timestamp") or tick.get("lastQuoteAt"))
        try:
            value = float(tick.get("mid"))
        except (TypeError, ValueError, OverflowError) as exc:
            raise MarketDataError("DXY value is invalid.") from exc
        source = str(tick.get("source") or "").strip()
        if (
            stamp is None or value <= 0 or not source
            or tick.get("stale") is True or tick.get("marketState") != "open"
            or not 0 <= now_ms - stamp <= 120_000
        ):
            raise MarketDataError("DXY tick is stale, closed, or unattributed.")
        body = self._get_json(
            BASE + "/api/DXY/ohlc", {"interval": "1h", "limit": 120}
        )
        rows = body.get("bars") if isinstance(body, dict) else None
        if not isinstance(rows, list):
            raise MarketDataError("DXY H1 history is unavailable.")
        bars = []
        for row in rows:
            if not isinstance(row, dict) or row.get("isOpen") is True:
                continue
            bar_ts = _timestamp(row.get("openTime") or row.get("timestamp") or row.get("ts"))
            try:
                o, h, low, c = (float(row[k]) for k in ("open", "high", "low", "close"))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if bar_ts and bar_ts + 3_600_000 <= now_ms and 0 < low <= min(o, c) <= max(o, c) <= h:
                bars.append({"ts": bar_ts, "open": o, "high": h, "low": low, "close": c})
        bars.sort(key=lambda item: item["ts"])
        closes = [bar["close"] for bar in bars]
        trend = "NEUTRAL"
        method = "BiQuote DXY spot; insufficient H1 history for directional classification"
        if len(closes) >= 55:
            fast, slow = _ema(closes[-80:], 20), _ema(closes[-80:], 50)
            slope = closes[-1] - closes[-7]
            trend = "BUY" if fast > slow and slope > 0 else (
                "SELL" if fast < slow and slope < 0 else "NEUTRAL"
            )
            method = "EMA20/EMA50 alignment + six-bar H1 close slope"
        return {
            "status": "FRESH" if len(bars) >= 55 else "PARTIAL",
            "value": value,
            "trend": trend,
            "source": "BiQuote:" + source,
            "ts": stamp,
            "timeframe": "H1",
            "method": method,
            "history_bars": len(bars),
            "bars": bars[-120:],
            "execution_enabled": False,
        }

    def _fetch_news(self, now_ms: int) -> dict[str, Any]:
        today = datetime.fromtimestamp(now_ms / 1000, timezone.utc).date()
        start = (today - timedelta(days=1)).isoformat()
        end = (today + timedelta(days=7)).isoformat()
        range_rows = self._get_json(
            BASE + "/api/calendar",
            {"countries": COUNTRIES, "importance": "low", "from": start, "to": end, "limit": 500},
        )
        upcoming_rows = self._get_json(
            BASE + "/api/calendar/upcoming",
            {"countries": COUNTRIES, "importance": "low", "limit": 500},
        )
        if not isinstance(range_rows, list) or not isinstance(upcoming_rows, list):
            raise MarketDataError("BiQuote calendar payload is invalid.")
        merged: dict[str, dict[str, Any]] = {}
        invalid = 0
        for row in range_rows + upcoming_rows:
            if not isinstance(row, dict):
                invalid += 1
                continue
            currency = str(row.get("currency") or "").upper()
            country = str(row.get("countryCode") or row.get("country") or "").upper()
            currency = currency if currency in CURRENCIES else COUNTRY_CURRENCY.get(country)
            impact = str(row.get("importance") or row.get("impact") or "").lower()
            time_mode = str(row.get("timeMode") or row.get("time_mode") or "unknown").lower()
            raw_time = row.get("time") or row.get("date")
            event_ts = _timestamp(raw_time) if time_mode == "exact" else None
            if currency not in CURRENCIES or impact not in {"high", "medium", "low"}:
                invalid += 1
                continue
            if time_mode == "exact" and event_ts is None:
                invalid += 1
                continue
            event = {
                "id": str(row.get("id") or row.get("eventId") or ""),
                "name": str(row.get("name") or row.get("title") or "Economic release")[:180],
                "currency": currency,
                "impact": impact,
                "event_at_ms": event_ts,
                "time_mode": time_mode,
                "all_day": time_mode != "exact",
                "actual": row.get("actual"),
                "forecast": row.get("forecast"),
                "previous": row.get("previous"),
                "source": "BiQuote calendar",
            }
            key = event["id"] or "|".join((currency, event["name"], str(event_ts or raw_time)))
            merged[key] = event
        events = sorted(
            merged.values(),
            key=lambda event: (event.get("event_at_ms") or 0, event["name"]),
        )
        truncated = len(range_rows) >= 500 or len(upcoming_rows) >= 500
        complete = bool(events and not truncated)
        return {
            "status": "available" if complete else "unknown",
            "source": "BiQuote Economic Calendar",
            "checked_at": now_ms,
            "events": events,
            "event_count": len(events),
            "coverage_start": start,
            "coverage_end": end,
            "coverage_scope": "USD/EUR/GBP; US, EU, GB and euro-area releases",
            "coverage_complete": complete,
            "truncated": truncated,
            "invalid_rows_skipped": invalid,
            "advisory_only": True,
            "full_pair_gate_clear": False,
        }

    def fetch_market_context(self, now_ms: int | None = None) -> dict[str, Any]:
        """Fetch BiQuote DXY and calendar context in the shape used by the ELIA 98 UI."""
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        try:
            dxy = self._fetch_dxy(now)
            dxy["candles"] = dxy.get("bars") or []
            dxy["status"] = "valid" if dxy.get("status") == "FRESH" else "unknown"
            dxy["reason"] = None if dxy["status"] == "valid" else "DXY spot/history is incomplete or stale."
            self.last_report["dxy"] = "FRESH" if dxy["status"] == "valid" else "PARTIAL"
        except MarketDataError as exc:
            dxy = {"status": "unknown", "trend": "UNKNOWN", "value": None,
                   "candles": [], "source": "BiQuote DXY", "reason": str(exc)}
            self.last_report["dxy"] = "UNAVAILABLE"
        try:
            news = self._fetch_news(now)
            news["reason"] = ("تقویم اقتصادی BiQuote دریافت شد."
                              if news.get("coverage_complete") else
                              "پوشش تقویم اقتصادی کامل تأیید نشده است.")
            self.last_report["news"] = "READY" if news.get("coverage_complete") else "PARTIAL"
        except MarketDataError as exc:
            news = {"status": "unknown", "source": "BiQuote Economic Calendar",
                    "checked_at": now, "events": [], "coverage_complete": False,
                    "advisory_only": True, "reason": str(exc)}
            self.last_report["news"] = "UNAVAILABLE"
        return {"dxy": dxy, "forex_calendar": news, "news": news,
                "fetched_at": now, "source": "BiQuote", "read_only": True}

    def fetch_snapshot(self, now_ms: int | None = None) -> dict[str, Any]:
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        quotes: dict[str, Any] = {}
        bars: dict[str, dict[str, list[dict[str, Any]]]] = {}
        quote_report: dict[str, Any] = {}
        candle_report: dict[str, Any] = {}
        for symbol in SYMBOLS:
            raw = self._get_json(BASE + f"/api/{symbol}", {"allowStale": "false"})
            quote = self.validate_quote(symbol, raw, now_ms=now, max_age_ms=self.max_quote_age_ms)
            quotes[symbol] = quote
            quote_report[symbol] = {
                "state": "FRESH",
                "age_ms": now - quote["ts"],
                "spread_pips": quote["spread_pips"],
                "source": quote["source"],
            }
            bars[symbol] = {}
            candle_report[symbol] = {}
            for timeframe, (interval, _duration) in FRAMES.items():
                raw_bars = self._get_json(
                    BASE + f"/api/{symbol}/ohlc",
                    {"interval": interval, "limit": 200},
                )
                clean = self.validate_bars(symbol, timeframe, raw_bars, now_ms=now)
                bars[symbol][timeframe] = clean
                candle_report[symbol][timeframe] = {
                    "state": "READY",
                    "count": len(clean),
                    "last_bar_ts": clean[-1]["ts"],
                    "source": "BiQuote OHLC",
                }

        try:
            dxy = self._fetch_dxy(now)
            dxy_state = dxy["status"]
        except MarketDataError as exc:
            dxy = {"status": "unknown", "trend": "UNKNOWN", "value": None,
                   "source": "BiQuote DXY", "ts": None, "reason": str(exc)}
            dxy_state = "UNAVAILABLE"
        try:
            news = self._fetch_news(now)
            news_state = "READY" if news["coverage_complete"] else "PARTIAL"
        except MarketDataError as exc:
            news = {"status": "unknown", "source": "BiQuote Economic Calendar",
                    "checked_at": now, "events": [], "coverage_complete": False,
                    "advisory_only": True, "reason": str(exc)}
            news_state = "UNAVAILABLE"

        received = int(time.time() * 1000)
        identity = "|".join(
            [str(received), *(str(quotes[s]["ts"]) for s in SYMBOLS)]
        )
        snapshot_id = sha256(("BiQuote|" + identity).encode()).hexdigest()[:24]
        data_valid = (
            all(quote_report[s]["state"] == "FRESH" for s in SYMBOLS)
            and all(len(bars[s][tf]) >= 60 for s in SYMBOLS for tf in FRAMES)
        )
        self.last_success_ms = received
        self.last_report = {
            "state": "READY" if data_valid else "PARTIAL",
            "provider": "BiQuote",
            "quotes": quote_report,
            "candles": candle_report,
            "dxy": dxy_state,
            "news": news_state,
            "snapshot_id": snapshot_id,
            "received_at_ms": received,
        }
        return {
            "provider": "BiQuote",
            "snapshot_id": snapshot_id,
            "as_of_ms": min(quotes[s]["ts"] for s in SYMBOLS),
            "received_at_ms": received,
            "quotes": quotes,
            "bars": bars,
            "dxy": dxy,
            "news": news,
            "data_valid": data_valid,
            "execution_enabled": False,
        }

    def status(self) -> dict[str, Any]:
        return {
            **self.last_report,
            "configured": True,
            "last_success_ms": self.last_success_ms,
            "api_key_exposed": False,
            "read_only": True,
        }

    def close(self) -> None:
        if self.owns_http:
            self.http.close()
