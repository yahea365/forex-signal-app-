"""Step 44: strict ingress for externally supplied second-source FX quotes.

This module validates shape, numeric values, timestamps and per-source monotonicity.
A source label is NOT proof of provider identity or independence. Network transport,
credential handling and provider authenticity must be implemented and verified separately.
"""
from __future__ import annotations

from math import isfinite
import re
from typing import Any

SUPPORTED_SYMBOLS = {"EURUSD", "GBPUSD"}
_TIINGO_ALIASES = {"tiingo", "tiingofx", "tiingofxstream", "tiingoruntime"}


def _timestamp(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer UTC milliseconds")
    return value


def _price(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite positive number")
    result = float(value)
    if not isfinite(result) or result <= 0:
        raise ValueError(f"{field} must be a finite positive number")
    return result


def _source_key(value: Any) -> tuple[str, str]:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("source must be a non-empty provider identifier")
    label = value.strip()
    key = re.sub(r"[^a-z0-9]", "", label.lower())
    if not key:
        raise ValueError("source identifier is invalid")
    if key in _TIINGO_ALIASES or key.startswith("tiingo"):
        raise ValueError("second source must not be Tiingo or a Tiingo alias")
    return label, key


class IndependentQuoteIngress:
    """Keep the latest validated observation per external source and symbol."""

    def __init__(self, *, symbol: str, max_sources: int = 3):
        normalized = symbol.strip().upper() if isinstance(symbol, str) else ""
        if normalized not in SUPPORTED_SYMBOLS:
            raise ValueError("symbol must be EURUSD or GBPUSD")
        if isinstance(max_sources, bool) or not isinstance(max_sources, int) or not 1 <= max_sources <= 8:
            raise ValueError("max_sources must be an integer from 1 to 8")
        self.symbol = normalized
        self.max_sources = max_sources
        self._observations: dict[str, dict[str, Any]] = {}
        self._last_source_ts: dict[str, int] = {}
        self._last_received_ts: dict[str, int] = {}

    def add(self, observation: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(observation, dict):
            raise ValueError("observation must be an object")
        symbol = observation.get("symbol")
        if not isinstance(symbol, str) or symbol.strip().upper() != self.symbol:
            raise ValueError("observation symbol mismatch")
        source_label, source_key = _source_key(observation.get("source"))
        source_ts = _timestamp(observation.get("source_timestamp_utc_ms"), "source_timestamp_utc_ms")
        received_ts = _timestamp(observation.get("received_at_utc_ms"), "received_at_utc_ms")
        connected = observation.get("connected")
        if not isinstance(connected, bool):
            raise ValueError("connected must be boolean")
        bid = _price(observation.get("bid"), "bid")
        ask = _price(observation.get("ask"), "ask")
        if bid > ask:
            raise ValueError("bid cannot exceed ask")
        if source_ts > received_ts + 1_000:
            raise ValueError("source timestamp is too far ahead of receipt timestamp")
        if source_key not in self._observations and len(self._observations) >= self.max_sources:
            raise ValueError("maximum independent source count reached")
        previous_source = self._last_source_ts.get(source_key)
        previous_received = self._last_received_ts.get(source_key)
        if previous_source is not None and source_ts <= previous_source:
            raise ValueError("source timestamp must increase strictly")
        if previous_received is not None and received_ts < previous_received:
            raise ValueError("receipt timestamp regression")

        clean = {
            "symbol": self.symbol,
            "source": source_label,
            "source_timestamp_utc_ms": source_ts,
            "received_at_utc_ms": received_ts,
            "connected": connected,
            "bid": bid,
            "ask": ask,
        }
        self._observations[source_key] = clean
        self._last_source_ts[source_key] = source_ts
        self._last_received_ts[source_key] = received_ts
        return {"accepted": True, "symbol": self.symbol, "source": source_label,
                "stored_source_count": len(self._observations),
                "provider_identity_verified": False, "independence_verified": False}

    def observations(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._observations.values()]

    def remove(self, source: str) -> bool:
        _, key = _source_key(source)
        existed = self._observations.pop(key, None) is not None
        self._last_source_ts.pop(key, None)
        self._last_received_ts.pop(key, None)
        return existed

    def snapshot(self) -> dict[str, Any]:
        return {"symbol": self.symbol, "source_count": len(self._observations),
                "sources": sorted(item["source"] for item in self._observations.values()),
                "provider_identity_verified": False, "independence_verified": False,
                "network_transport_implemented": False}
