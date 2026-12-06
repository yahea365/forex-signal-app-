"""Fail-closed live-feed health evaluator (Step 38).

This is a deterministic monitoring core. It does not open network connections and
cannot prove that a provider is authentic. Callers must supply UTC source times
and local receipt times from a trusted clock/transport layer.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from math import isfinite
from typing import Any


@dataclass(frozen=True)
class FeedHealthThresholds:
    max_source_age_ms_scalp: int = 5_000
    max_source_age_ms_swing: int = 120_000
    max_receipt_silence_ms: int = 10_000
    max_future_skew_ms: int = 1_000
    max_cross_source_mid_diff_pips: float = 1.5
    max_single_tick_jump_pips: float = 15.0
    recovery_quotes_required: int = 3
    pip_size: float = 0.0001

    def validate(self) -> None:
        for name in ("max_source_age_ms_scalp", "max_source_age_ms_swing",
                     "max_receipt_silence_ms", "max_future_skew_ms",
                     "recovery_quotes_required"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        for name in ("max_cross_source_mid_diff_pips",
                     "max_single_tick_jump_pips", "pip_size"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a finite positive number")
        if self.recovery_quotes_required < 1:
            raise ValueError("recovery_quotes_required must be at least 1")
        if self.max_source_age_ms_scalp > self.max_source_age_ms_swing:
            raise ValueError("scalp freshness limit cannot exceed swing limit")


def _valid_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _valid_price(v: Any) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and isfinite(v) and v > 0)


class LiveFeedHealthMonitor:
    """Track independent provider clocks and fail closed on stale/disconnected feeds."""

    def __init__(self, thresholds: FeedHealthThresholds | None = None):
        self.thresholds = thresholds or FeedHealthThresholds()
        self.thresholds.validate()
        self._last: dict[tuple[str, str], dict[str, Any]] = {}
        self._recovery: dict[tuple[str, str], int] = {}
        self._was_unhealthy: set[tuple[str, str]] = set()

    def evaluate(self, observations: list[dict[str, Any]], *, now_utc_ms: int) -> dict[str, Any]:
        if not _valid_int(now_utc_ms):
            raise ValueError("now_utc_ms must be a non-negative integer")
        if not isinstance(observations, list) or not observations:
            raise ValueError("observations must be a non-empty list")

        seen: set[tuple[str, str]] = set()
        per_feed: dict[str, dict[str, Any]] = {}
        by_symbol: dict[str, list[dict[str, Any]]] = {}
        for obs in observations:
            if not isinstance(obs, dict):
                raise ValueError("each observation must be an object")
            symbol, source = obs.get("symbol"), obs.get("source")
            if not isinstance(symbol, str) or not symbol.strip() or not isinstance(source, str) or not source.strip():
                raise ValueError("symbol and source are required")
            key = (symbol.upper(), source)
            if key in seen:
                raise ValueError(f"duplicate observation for {key}")
            seen.add(key)

            source_ts = obs.get("source_timestamp_utc_ms")
            received_ts = obs.get("received_at_utc_ms")
            connected = obs.get("connected")
            bid, ask = obs.get("bid"), obs.get("ask")
            reasons: list[str] = []
            warnings: list[str] = []
            if not _valid_int(source_ts) or not _valid_int(received_ts):
                raise ValueError("source and receipt timestamps must be non-negative integer UTC milliseconds")
            if not isinstance(connected, bool):
                raise ValueError("connected must be boolean")
            if not _valid_price(bid) or not _valid_price(ask) or bid > ask:
                reasons.append("INVALID_BID_ASK")

            age = now_utc_ms - source_ts
            receipt_age = now_utc_ms - received_ts
            if age < -self.thresholds.max_future_skew_ms:
                reasons.append("SOURCE_TIMESTAMP_IN_FUTURE")
            elif age < 0:
                warnings.append("SOURCE_CLOCK_SLIGHTLY_AHEAD")
            elif age > self.thresholds.max_source_age_ms_swing:
                reasons.append("SOURCE_QUOTE_STALE")
            if receipt_age < -self.thresholds.max_future_skew_ms:
                reasons.append("RECEIPT_TIMESTAMP_IN_FUTURE")
            elif receipt_age > self.thresholds.max_receipt_silence_ms:
                reasons.append("RECEIPT_SILENCE_TIMEOUT")
            if not connected:
                reasons.append("SOURCE_DISCONNECTED")

            mid = (float(bid) + float(ask)) / 2 if _valid_price(bid) and _valid_price(ask) else None
            previous = self._last.get(key)
            if mid is not None and previous and key not in self._was_unhealthy and source_ts > previous["source_timestamp_utc_ms"]:
                jump = abs(mid - previous["mid"]) / self.thresholds.pip_size
                if jump > self.thresholds.max_single_tick_jump_pips:
                    reasons.append("ABNORMAL_SINGLE_TICK_JUMP")
            elif previous and source_ts < previous["source_timestamp_utc_ms"]:
                reasons.append("SOURCE_TIMESTAMP_REGRESSION")
            elif previous and source_ts == previous["source_timestamp_utc_ms"]:
                warnings.append("DUPLICATE_SOURCE_TIMESTAMP")

            healthy = not reasons
            if healthy and mid is not None:
                if key in self._was_unhealthy:
                    self._recovery[key] = self._recovery.get(key, 0) + 1
                    if self._recovery[key] < self.thresholds.recovery_quotes_required:
                        healthy = False
                        warnings.append("RECOVERY_WARMUP")
                    else:
                        self._was_unhealthy.discard(key)
                        self._recovery.pop(key, None)
                if healthy and (previous is None or source_ts >= previous["source_timestamp_utc_ms"]):
                    self._last[key] = {"source_timestamp_utc_ms": source_ts, "mid": mid}
            else:
                self._was_unhealthy.add(key)
                self._recovery[key] = 0

            status = "HEALTHY" if healthy else "WAIT"
            item = {
                "symbol": key[0], "source": source, "status": status,
                "source_timestamp_utc_ms": source_ts,
                "received_at_utc_ms": received_ts,
                "source_age_ms": age, "receipt_silence_ms": receipt_age,
                "mid": mid, "reasons": reasons, "warnings": warnings,
                "connected": connected,
            }
            per_feed[f"{key[0]}:{source}"] = item
            by_symbol.setdefault(key[0], []).append(item)

        symbol_results: dict[str, Any] = {}
        for symbol, feeds in by_symbol.items():
            healthy_feeds = [f for f in feeds if f["status"] == "HEALTHY"]
            cross_diff = None
            cross_ok = False
            if len(feeds) >= 2 and all(f["mid"] is not None for f in feeds):
                mids = [f["mid"] for f in feeds]
                cross_diff = (max(mids) - min(mids)) / self.thresholds.pip_size
                cross_ok = cross_diff <= self.thresholds.max_cross_source_mid_diff_pips
            reasons = []
            if len(feeds) < 2:
                reasons.append("INDEPENDENT_SOURCE_PAIR_REQUIRED")
            if len(healthy_feeds) != len(feeds):
                reasons.append("ONE_OR_MORE_FEEDS_UNHEALTHY")
            if not cross_ok:
                reasons.append("CROSS_SOURCE_PRICE_MISMATCH" if cross_diff is not None
                                else "CROSS_SOURCE_COMPARISON_UNAVAILABLE")
            scalp_ok = (not reasons and all(f["source_age_ms"] <= self.thresholds.max_source_age_ms_scalp
                                            for f in feeds))
            swing_ok = (not reasons and all(f["source_age_ms"] <= self.thresholds.max_source_age_ms_swing
                                            for f in feeds))
            if not scalp_ok and swing_ok:
                warnings = ["SCALP_FRESHNESS_NOT_MET"]
            else:
                warnings = []
            symbol_results[symbol] = {
                "status": "HEALTHY" if not reasons else "WAIT",
                "cross_source_mid_difference_pips": round(cross_diff, 4) if cross_diff is not None else None,
                "scalp_data_eligible": scalp_ok,
                "swing_data_eligible": swing_ok,
                "signal_eligible": False,
                "reasons": reasons,
                "warnings": warnings,
            }

        overall_wait = any(v["status"] != "HEALTHY" for v in symbol_results.values())
        return {
            "schema_version": "1.0",
            "evaluated_at_utc_ms": now_utc_ms,
            "status": "WAIT" if overall_wait else "HEALTHY",
            "feeds": per_feed,
            "symbols": symbol_results,
            "thresholds": asdict(self.thresholds),
            "is_live": False,
            "live_connection_verified": False,
            "signal_eligible": False,
            "execution_enabled": False,
            "interpretation": "Deterministic health assessment of supplied observations only; no provider connection or authenticity is verified.",
        }
