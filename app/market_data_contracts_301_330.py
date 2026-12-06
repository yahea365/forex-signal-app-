"""Stages 301-330: strict external-market-data contracts (no network or orders)."""
from __future__ import annotations
from dataclasses import dataclass
from math import isfinite
from typing import Any

SUPPORTED_SYMBOLS = {"EURUSD", "GBPUSD"}
TIMEFRAMES = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}

class MarketDataContractError(ValueError):
    pass

def _number(value: Any, field: str, *, positive: bool = True) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MarketDataContractError(f"{field}: numeric value required")
    result = float(value)
    if not isfinite(result) or (positive and result <= 0):
        raise MarketDataContractError(f"{field}: invalid finite value")
    return result

def _timestamp(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise MarketDataContractError(f"{field}: UTC milliseconds required")
    return value

@dataclass(frozen=True)
class Quote:
    symbol: str
    bid: float
    ask: float
    source: str
    timestamp_utc_ms: int
    received_at_utc_ms: int

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2

    @property
    def spread(self) -> float:
        return self.ask - self.bid

def normalize_quote(raw: Any, *, now_utc_ms: int, max_age_ms: int = 5_000) -> Quote:
    """Validate a provider quote. A valid shape does not authenticate its source."""
    if not isinstance(raw, dict):
        raise MarketDataContractError("quote object required")
    symbol = raw.get("symbol")
    if not isinstance(symbol, str) or symbol.strip().upper() not in SUPPORTED_SYMBOLS:
        raise MarketDataContractError("unsupported symbol")
    source = raw.get("source")
    if not isinstance(source, str) or not source.strip():
        raise MarketDataContractError("source identifier required")
    bid, ask = _number(raw.get("bid"), "bid"), _number(raw.get("ask"), "ask")
    if ask < bid:
        raise MarketDataContractError("crossed market")
    ts = _timestamp(raw.get("timestamp_utc_ms"), "timestamp_utc_ms")
    received = _timestamp(raw.get("received_at_utc_ms"), "received_at_utc_ms")
    now = _timestamp(now_utc_ms, "now_utc_ms")
    if isinstance(max_age_ms, bool) or not isinstance(max_age_ms, int) or max_age_ms < 0:
        raise MarketDataContractError("max_age_ms invalid")
    if ts > now or received > now or received < ts:
        raise MarketDataContractError("future or regressed quote timestamp")
    if now - ts > max_age_ms:
        raise MarketDataContractError("stale quote")
    return Quote(symbol.strip().upper(), bid, ask, source.strip(), ts, received)

def validate_ohlc_bars(raw: Any, *, timeframe: str, now_utc_ms: int,
                       max_age_ms: int, min_bars: int = 2) -> list[dict[str, Any]]:
    """Validate strictly ordered closed OHLC bars; never fills gaps or creates bars."""
    if timeframe not in TIMEFRAMES:
        raise MarketDataContractError("unsupported timeframe")
    now = _timestamp(now_utc_ms, "now_utc_ms")
    if not isinstance(raw, list) or len(raw) < min_bars:
        raise MarketDataContractError("insufficient bars")
    if isinstance(min_bars, bool) or not isinstance(min_bars, int) or min_bars < 1:
        raise MarketDataContractError("min_bars invalid")
    step = TIMEFRAMES[timeframe]
    clean = []
    previous = None
    for item in raw:
        if not isinstance(item, dict):
            raise MarketDataContractError("bar object required")
        ts = _timestamp(item.get("timestamp_utc_ms"), "bar timestamp")
        vals = {k: _number(item.get(k), k) for k in ("open", "high", "low", "close")}
        o,h,l,c = vals["open"], vals["high"], vals["low"], vals["close"]
        if h < max(o,l,c) or l > min(o,h,c):
            raise MarketDataContractError("inconsistent OHLC")
        if ts % step != 0:
            raise MarketDataContractError("bar timestamp not aligned to timeframe")
        if previous is not None and ts - previous != step:
            raise MarketDataContractError("duplicate, unordered or missing bar interval")
        if ts + step > now:
            raise MarketDataContractError("in-progress or future bar")
        previous = ts
        clean.append({"timestamp_utc_ms": ts, **vals})
    if now - (clean[-1]["timestamp_utc_ms"] + step) > max_age_ms:
        raise MarketDataContractError("latest closed bar stale")
    return clean

def context_readiness(*, dxy: dict | None, calendar: dict | None,
                      now_utc_ms: int, max_dxy_age_ms: int = 3_600_000,
                      max_calendar_age_ms: int = 900_000) -> dict[str, Any]:
    """DXY/calendar context is UNKNOWN unless independent timestamped evidence is fresh."""
    now = _timestamp(now_utc_ms, "now_utc_ms")
    reasons = []
    for label, item, limit in (("DXY", dxy, max_dxy_age_ms),
                               ("CALENDAR", calendar, max_calendar_age_ms)):
        if not isinstance(item, dict):
            reasons.append(f"{label}_MISSING")
            continue
        ts = item.get("timestamp_utc_ms")
        if not isinstance(ts, int) or isinstance(ts, bool) or ts < 0 or ts > now:
            reasons.append(f"{label}_TIMESTAMP_INVALID")
        elif now - ts > limit:
            reasons.append(f"{label}_STALE")
        if item.get("verified") is not True:
            reasons.append(f"{label}_NOT_VERIFIED")
        if not isinstance(item.get("source"), str) or not item["source"].strip():
            reasons.append(f"{label}_SOURCE_MISSING")
    return {"status": "READY" if not reasons else "UNKNOWN",
            "signal_context_allowed": not reasons, "reasons": reasons}

def scalp_data_readiness(*, quote: Quote | None, m5_bars: list | None,
                         now_utc_ms: int) -> dict[str, Any]:
    """Scalping remains blocked without a fresh quote and validated independent M5 history."""
    reasons = []
    if not isinstance(quote, Quote):
        reasons.append("VALIDATED_QUOTE_REQUIRED")
    elif now_utc_ms - quote.timestamp_utc_ms < 0 or now_utc_ms - quote.timestamp_utc_ms > 5_000:
        reasons.append("QUOTE_STALE")
    if not isinstance(m5_bars, list) or len(m5_bars) < 30:
        reasons.append("MINIMUM_M5_HISTORY_REQUIRED")
    return {"status": "READY" if not reasons else "WAIT",
            "signal_allowed": not reasons, "reasons": reasons}
