"""Step 45: strict runtime readiness gate for an exact two-feed FX quote pair.

This evaluates caller-supplied observations only. It does not authenticate a
provider, establish organisational independence, open a network connection,
or authorize signals/orders. Missing or ambiguous evidence fails closed.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from math import isfinite
from typing import Any


@dataclass(frozen=True)
class LivePairThresholds:
    max_swing_quote_age_ms: int = 120_000
    max_scalp_quote_age_ms: int = 5_000
    max_source_timestamp_skew_ms: int = 2_000
    max_receipt_timestamp_skew_ms: int = 2_000
    max_mid_difference_pips: float = 1.5
    max_spread_pips: float = 5.0
    pip_size: float = 0.0001

    def validate(self) -> None:
        for name in ("max_swing_quote_age_ms", "max_scalp_quote_age_ms",
                     "max_source_timestamp_skew_ms", "max_receipt_timestamp_skew_ms"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.max_scalp_quote_age_ms > self.max_swing_quote_age_ms:
            raise ValueError("scalp age limit cannot exceed swing age limit")
        for name in ("max_mid_difference_pips", "max_spread_pips", "pip_size"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a finite positive number")


def _int_ms(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _price(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and isfinite(value) and value > 0)


class LiveQuotePairGate:
    """Assess exact two-source freshness and quote agreement for one symbol."""

    def __init__(self, *, symbol: str, thresholds: LivePairThresholds | None = None):
        normalized = symbol.strip().upper() if isinstance(symbol, str) else ""
        if normalized not in {"EURUSD", "GBPUSD"}:
            raise ValueError("symbol must be EURUSD or GBPUSD")
        self.symbol = normalized
        self.thresholds = thresholds or LivePairThresholds()
        self.thresholds.validate()

    def evaluate(self, observations: list[dict[str, Any]], *, now_utc_ms: int) -> dict[str, Any]:
        if not _int_ms(now_utc_ms):
            raise ValueError("now_utc_ms must be a non-negative integer UTC millisecond value")
        if not isinstance(observations, list):
            raise ValueError("observations must be a list")

        reasons: list[str] = []
        feeds: list[dict[str, Any]] = []
        seen: set[str] = set()
        if len(observations) != 2:
            reasons.append("EXACTLY_TWO_FEEDS_REQUIRED")

        for obs in observations[:2]:
            if not isinstance(obs, dict):
                reasons.append("INVALID_OBSERVATION")
                continue
            source = obs.get("source")
            symbol = obs.get("symbol")
            source_ts = obs.get("source_timestamp_utc_ms")
            received_ts = obs.get("received_at_utc_ms")
            connected = obs.get("connected")
            bid, ask = obs.get("bid"), obs.get("ask")
            if not isinstance(source, str) or not source.strip():
                reasons.append("SOURCE_ID_REQUIRED")
                continue
            source_key = source.strip().casefold()
            if source_key in seen:
                reasons.append("DUPLICATE_SOURCE_ID")
            seen.add(source_key)
            if not isinstance(symbol, str) or symbol.strip().upper() != self.symbol:
                reasons.append("SYMBOL_MISMATCH")
            if not _int_ms(source_ts) or not _int_ms(received_ts):
                reasons.append("INVALID_TIMESTAMP")
                continue
            if not isinstance(connected, bool) or not connected:
                reasons.append("SOURCE_DISCONNECTED")
            if not _price(bid) or not _price(ask) or ( _price(bid) and _price(ask) and bid > ask):
                reasons.append("INVALID_BID_ASK")
                continue
            age = now_utc_ms - source_ts
            receipt_age = now_utc_ms - received_ts
            if age < 0:
                reasons.append("SOURCE_TIMESTAMP_IN_FUTURE")
            elif age > self.thresholds.max_swing_quote_age_ms:
                reasons.append("SWING_QUOTE_STALE")
            if receipt_age < 0:
                reasons.append("RECEIPT_TIMESTAMP_IN_FUTURE")
            mid = (float(bid) + float(ask)) / 2
            spread_pips = (float(ask) - float(bid)) / self.thresholds.pip_size
            if spread_pips > self.thresholds.max_spread_pips:
                reasons.append("SPREAD_ABOVE_LIMIT")
            feeds.append({"source": source.strip(), "source_timestamp_utc_ms": source_ts,
                          "received_at_utc_ms": received_ts, "source_age_ms": age,
                          "receipt_age_ms": receipt_age, "mid": mid,
                          "spread_pips": spread_pips, "connected": connected})

        mid_diff = source_skew = receipt_skew = None
        if len(feeds) == 2:
            mid_diff = abs(feeds[0]["mid"] - feeds[1]["mid"]) / self.thresholds.pip_size
            source_skew = abs(feeds[0]["source_timestamp_utc_ms"] - feeds[1]["source_timestamp_utc_ms"])
            receipt_skew = abs(feeds[0]["received_at_utc_ms"] - feeds[1]["received_at_utc_ms"])
            if source_skew > self.thresholds.max_source_timestamp_skew_ms:
                reasons.append("SOURCE_TIMESTAMP_SKEW_TOO_HIGH")
            if receipt_skew > self.thresholds.max_receipt_timestamp_skew_ms:
                reasons.append("RECEIPT_TIMESTAMP_SKEW_TOO_HIGH")
            if mid_diff > self.thresholds.max_mid_difference_pips:
                reasons.append("CROSS_SOURCE_PRICE_MISMATCH")
        else:
            reasons.append("PAIR_COMPARISON_UNAVAILABLE")

        swing_ok = not reasons and len(feeds) == 2
        scalp_ok = swing_ok and all(f["source_age_ms"] <= self.thresholds.max_scalp_quote_age_ms for f in feeds)
        warnings = []
        if swing_ok and not scalp_ok:
            warnings.append("SCALP_FRESHNESS_NOT_MET")
        return {
            "schema_version": "1.0", "symbol": self.symbol,
            "status": "HEALTHY" if swing_ok else "WAIT",
            "scalp_data_eligible": scalp_ok, "swing_data_eligible": swing_ok,
            "feeds": feeds, "cross_source_mid_difference_pips": round(mid_diff, 4) if mid_diff is not None else None,
            "source_timestamp_skew_ms": source_skew, "receipt_timestamp_skew_ms": receipt_skew,
            "thresholds": asdict(self.thresholds), "reasons": sorted(set(reasons)), "warnings": warnings,
            "provider_identity_verified": False, "independence_verified": False,
            "is_live": False, "signal_eligible": False, "execution_enabled": False,
            "interpretation": "Pair-quality assessment of supplied observations only; provider identity, source independence and network liveness are not authenticated."
        }
