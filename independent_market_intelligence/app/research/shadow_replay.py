"""Deterministic replay and outcome calculation for Shadow candidate lifecycle.

This replay consumes recorded market bars only. It refuses to invent prices and
marks ambiguous paths as unresolved instead of assuming favorable fills.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence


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


def replay_candidate(spec: ReplaySpec, bars: Sequence[Mapping[str, float | str]],
                    is_oos: bool, max_gap_seconds: int | None = None) -> ReplayResult:
    if spec.family not in ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT"):
        raise ValueError("Unknown family")
    if spec.side not in ("LONG", "SHORT") or spec.entry_price <= 0:
        raise ValueError("Invalid side/entry price")
    if spec.horizon_bars <= 0 or not spec.source_ids or not spec.preregistration_id:
        raise ValueError("Replay requires horizon, provenance and preregistration")
    if not bars:
        return ReplayResult(spec.candidate_id, "UNRESOLVED", None, None, None, None, None,
                            "NO_RECORDED_BARS", False, is_oos, False)
    relevant = [b for b in bars if str(b.get("time", "")) > spec.entry_time]
    relevant = relevant[:spec.horizon_bars]
    if not relevant:
        return ReplayResult(spec.candidate_id, "UNRESOLVED", None, None, None, None, None,
                            "NO_POST_ENTRY_BARS", False, is_oos, False)
    for bar in relevant:
        if not all(k in bar for k in ("time", "high", "low", "close")):
            raise ValueError("Bar missing timestamp/high/low/close")
        if float(bar["high"]) < float(bar["low"]) or float(bar["low"]) <= 0:
            raise ValueError("Invalid OHLC bar")
    exit_price = float(relevant[-1]["close"])
    exit_time = str(relevant[-1]["time"])
    status, reason, ambiguous = "HORIZON_EXIT", "HORIZON_REACHED", False
    for bar in relevant:
        high, low = float(bar["high"]), float(bar["low"])
        if spec.side == "LONG":
            stop_hit, target_hit = low <= spec.stop_price, high >= spec.target_price
        else:
            stop_hit, target_hit = high >= spec.stop_price, low <= spec.target_price
        if stop_hit and target_hit:
            status, reason, ambiguous = "UNRESOLVED", "STOP_AND_TARGET_SAME_BAR_PATH_AMBIGUOUS", True
            exit_price, exit_time = None, None
            break
        if stop_hit:
            status, reason = "STOP_EXIT", "STOP_TRIGGERED"
            exit_price, exit_time = spec.stop_price, str(bar["time"])
            break
        if target_hit:
            status, reason = "TARGET_EXIT", "TARGET_TRIGGERED"
            exit_price, exit_time = spec.target_price, str(bar["time"])
            break
    if ambiguous or exit_price is None:
        return ReplayResult(spec.candidate_id, status, exit_time, exit_price, None, None, None,
                            reason, False, is_oos, True)
    direction = 1 if spec.side == "LONG" else -1
    gross = direction * (exit_price - spec.entry_price) / spec.entry_price * 10000
    elapsed_days = max(0.0, (len(relevant) * 1.0) / 1440.0)
    costs = spec.spread_bps + spec.commission_bps + spec.slippage_bps + spec.swap_bps_per_day * elapsed_days
    return ReplayResult(spec.candidate_id, status, exit_time, exit_price, gross, costs,
                        gross-costs, reason, True, is_oos, False)
