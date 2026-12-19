"""Deterministic, fail-closed replay over recorded market bars.

Prices and timestamps are never synthesized. Ambiguous intrabar stop/target
ordering remains unresolved. Costs are explicit inputs; swap is prorated over
actual elapsed UTC time (a research convention, not a broker-specific schedule).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Mapping, Sequence


FAMILIES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")


@dataclass(frozen=True)
class ReplaySpec:
    candidate_id: str
    family: str
    symbol: str
    snapshot_id: str
    entry_time: str
    side: str
    entry_price: float
    stop_price: float
    target_price: float
    horizon_bars: int
    spread_bps: float
    commission_bps: float
    slippage_bps: float
    swap_bps_per_day: float
    preregistration_id: str
    source_ids: tuple[str, ...]


@dataclass(frozen=True)
class ReplayResult:
    candidate_id: str
    status: str
    exit_time: str | None
    exit_price: float | None
    gross_return_bps: float | None
    costs_bps: float | None
    net_return_bps: float | None
    reason: str
    closed: bool
    oos: bool
    ambiguous: bool


def _utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Timestamp must be a non-empty ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Timestamp must include an explicit timezone")
    return parsed.astimezone(timezone.utc)


def _unresolved(spec: ReplaySpec, is_oos: bool, reason: str) -> ReplayResult:
    return ReplayResult(spec.candidate_id, "UNRESOLVED", None, None, None, None, None,
                        reason, False, is_oos, False)


def replay_candidate(spec: ReplaySpec, bars: Sequence[Mapping[str, float | str]],
                    is_oos: bool, max_gap_seconds: int | None = None) -> ReplayResult:
    if spec.family not in FAMILIES:
        raise ValueError("Unknown family")
    if spec.side not in ("LONG", "SHORT") or not isfinite(spec.entry_price) or spec.entry_price <= 0:
        raise ValueError("Invalid side/entry price")
    prices = (spec.stop_price, spec.target_price)
    if any(not isfinite(value) or value <= 0 for value in prices):
        raise ValueError("Stop and target must be finite positive prices")
    if spec.side == "LONG" and not spec.stop_price < spec.entry_price < spec.target_price:
        raise ValueError("LONG requires stop < entry < target")
    if spec.side == "SHORT" and not spec.target_price < spec.entry_price < spec.stop_price:
        raise ValueError("SHORT requires target < entry < stop")
    if spec.horizon_bars <= 0 or not spec.source_ids or not spec.preregistration_id:
        raise ValueError("Replay requires horizon, provenance and preregistration")
    costs_input = (spec.spread_bps, spec.commission_bps, spec.slippage_bps,
                   spec.swap_bps_per_day)
    if any(not isfinite(value) for value in costs_input):
        raise ValueError("All cost inputs must be finite")
    if any(value < 0 for value in costs_input[:3]):
        raise ValueError("Spread, commission and slippage cannot be negative")
    if max_gap_seconds is not None and max_gap_seconds <= 0:
        raise ValueError("max_gap_seconds must be positive")

    entry = _utc(spec.entry_time)
    if not bars:
        return _unresolved(spec, is_oos, "NO_RECORDED_BARS")
    parsed_bars = []
    for bar in bars:
        if not all(key in bar for key in ("time", "high", "low", "close")):
            raise ValueError("Bar missing timestamp/high/low/close")
        timestamp = _utc(str(bar["time"]))
        high, low, close = float(bar["high"]), float(bar["low"]), float(bar["close"])
        if not all(isfinite(value) and value > 0 for value in (high, low, close)):
            raise ValueError("OHLC prices must be finite and positive")
        if high < low or close > high or close < low:
            raise ValueError("Invalid OHLC relationship")
        if timestamp > entry:
            parsed_bars.append((timestamp, bar, high, low, close))
    parsed_bars.sort(key=lambda item: item[0])
    if not parsed_bars:
        return _unresolved(spec, is_oos, "NO_POST_ENTRY_BARS")
    times = [item[0] for item in parsed_bars]
    if len(times) != len(set(times)):
        raise ValueError("Duplicate market-bar timestamps")
    if max_gap_seconds is not None:
        previous = entry
        for timestamp in times:
            if (timestamp - previous).total_seconds() > max_gap_seconds:
                return _unresolved(spec, is_oos, "MARKET_DATA_GAP_EXCEEDS_LIMIT")
            previous = timestamp

    relevant = parsed_bars[:spec.horizon_bars]
    exit_price = relevant[-1][4]
    exit_time = relevant[-1][0]
    status, reason = "HORIZON_EXIT", "HORIZON_REACHED"
    for timestamp, _bar, high, low, _close in relevant:
        if spec.side == "LONG":
            stop_hit, target_hit = low <= spec.stop_price, high >= spec.target_price
        else:
            stop_hit, target_hit = high >= spec.stop_price, low <= spec.target_price
        if stop_hit and target_hit:
            return ReplayResult(spec.candidate_id, "UNRESOLVED", None, None, None, None, None,
                                "STOP_AND_TARGET_SAME_BAR_PATH_AMBIGUOUS", False, is_oos, True)
        if stop_hit:
            status, reason, exit_price, exit_time = "STOP_EXIT", "STOP_TRIGGERED", spec.stop_price, timestamp
            break
        if target_hit:
            status, reason, exit_price, exit_time = "TARGET_EXIT", "TARGET_TRIGGERED", spec.target_price, timestamp
            break

    direction = 1 if spec.side == "LONG" else -1
    gross = direction * (exit_price - spec.entry_price) / spec.entry_price * 10000
    elapsed_days = max(0.0, (exit_time - entry).total_seconds() / 86400.0)
    costs = (spec.spread_bps + spec.commission_bps + spec.slippage_bps
             + spec.swap_bps_per_day * elapsed_days)
    return ReplayResult(spec.candidate_id, status, exit_time.isoformat(), exit_price,
                        gross, costs, gross - costs, reason, True, is_oos, False)
