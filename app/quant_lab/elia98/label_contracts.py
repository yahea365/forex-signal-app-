"""Deterministic, fail-closed primitives for ELIA98 historical label construction.

This module defines software semantics only. It does not choose horizon durations,
estimate probabilities, execute orders, or assert scientific acceptance.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Literal, Sequence

Side = Literal["BUY", "SELL"]
Horizon = Literal["SCALP", "SWING", "MULTI_DAY"]


@dataclass(frozen=True)
class HorizonPolicy:
    horizon: Horizon
    decision_frame: str
    context_frame: str
    max_holding_ms: int | None
    clock: Literal["TRADING_TIME", "WALL_CLOCK"] | None
    entry_wait_ms: int | None
    version: str

    def validate(self) -> None:
        if not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("POLICY_VERSION_REQUIRED")
        if self.horizon not in {"SCALP", "SWING", "MULTI_DAY"}:
            raise ValueError("UNKNOWN_HORIZON")
        if (not isinstance(self.max_holding_ms, int) or isinstance(self.max_holding_ms, bool)
                or self.max_holding_ms <= 0):
            raise ValueError("MAX_HOLDING_DURATION_UNRESOLVED")
        if (not isinstance(self.entry_wait_ms, int) or isinstance(self.entry_wait_ms, bool)
                or self.entry_wait_ms <= 0):
            raise ValueError("ENTRY_WAIT_LIMIT_UNRESOLVED")
        if self.clock not in {"TRADING_TIME", "WALL_CLOCK"}:
            raise ValueError("DURATION_CLOCK_UNRESOLVED")
        expected = {
            "SCALP": ("M5", "M15"),
            "SWING": ("H1", "H4"),
            "MULTI_DAY": ("H4", "D1"),
        }
        if (self.decision_frame, self.context_frame) != expected[self.horizon]:
            raise ValueError("HORIZON_FRAME_PAIR_MISMATCH")


@dataclass(frozen=True)
class Quote:
    event_ts_ms: int
    available_ts_ms: int
    bid: float
    ask: float
    quote_id: str

    def validate(self) -> None:
        if (not isinstance(self.event_ts_ms, int) or isinstance(self.event_ts_ms, bool)
                or not isinstance(self.available_ts_ms, int) or isinstance(self.available_ts_ms, bool)
                or self.event_ts_ms < 0 or self.available_ts_ms < self.event_ts_ms):
            raise ValueError("INVALID_QUOTE_TIMESTAMPS")
        if (not isinstance(self.quote_id, str) or not self.quote_id
                or not isinstance(self.bid, (int, float)) or isinstance(self.bid, bool)
                or not isinstance(self.ask, (int, float)) or isinstance(self.ask, bool)
                or not math.isfinite(self.bid) or not math.isfinite(self.ask)
                or self.bid <= 0 or self.ask < self.bid):
            raise ValueError("INVALID_QUOTE_PAYLOAD")


@dataclass(frozen=True)
class LabelInterval:
    sample_id: str
    feature_start_ms: int
    decision_ms: int
    entry_ms: int
    label_end_ms: int

    def validate(self) -> None:
        if not isinstance(self.sample_id, str) or not self.sample_id:
            raise ValueError("SAMPLE_ID_REQUIRED")
        timestamps = (self.feature_start_ms, self.decision_ms, self.entry_ms, self.label_end_ms)
        if any(not isinstance(value, int) or isinstance(value, bool) for value in timestamps):
            raise ValueError("INVALID_SAMPLE_INTERVAL")
        if not (0 <= self.feature_start_ms <= self.decision_ms < self.entry_ms <= self.label_end_ms):
            raise ValueError("INVALID_SAMPLE_INTERVAL")


def first_executable_entry(
    quotes: Iterable[Quote], *, decision_ms: int, decision_available_ms: int,
    max_wait_ms: int, max_quote_age_ms: int, side: Side,
) -> tuple[Quote | None, float | None, str]:
    """Choose the first quote as it becomes available, never by event-time hindsight."""
    if side not in {"BUY", "SELL"}:
        raise ValueError("INVALID_SIDE")
    if (not isinstance(decision_ms, int) or isinstance(decision_ms, bool)
            or not isinstance(decision_available_ms, int) or isinstance(decision_available_ms, bool)
            or decision_ms < 0 or decision_available_ms < decision_ms):
        raise ValueError("INVALID_DECISION_TIMESTAMPS")
    if (not isinstance(max_wait_ms, int) or isinstance(max_wait_ms, bool)
            or max_wait_ms <= 0):
        raise ValueError("ENTRY_WAIT_LIMIT_UNRESOLVED")
    if (not isinstance(max_quote_age_ms, int) or isinstance(max_quote_age_ms, bool)
            or max_quote_age_ms <= 0):
        raise ValueError("MAX_QUOTE_AGE_UNRESOLVED")
    eligible = []
    for quote in quotes:
        quote.validate()
        if (
            quote.event_ts_ms > decision_ms
            and quote.available_ts_ms > decision_available_ms
            and quote.available_ts_ms <= decision_available_ms + max_wait_ms
            and quote.available_ts_ms - quote.event_ts_ms <= max_quote_age_ms
        ):
            eligible.append(quote)
    if not eligible:
        return None, None, "NO_ENTRY"
    chosen = min(eligible, key=lambda q: (q.available_ts_ms, q.event_ts_ms, q.quote_id))
    return chosen, (chosen.ask if side == "BUY" else chosen.bid), "ENTRY_SELECTED"


def executable_exit_price(quote: Quote, *, side: Side) -> float:
    quote.validate()
    if side not in {"BUY", "SELL"}:
        raise ValueError("INVALID_SIDE")
    return quote.bid if side == "BUY" else quote.ask


def classify_ohlc_bar(
    *, side: Side, high: float, low: float, stop: float,
    target: float,
) -> Literal["STOP_ONLY", "TARGET_ONLY", "NO_TOUCH", "AMBIGUOUS_PATH"]:
    """Conservative path classifier; assumes OHLC range is for executable side prices."""
    if side not in {"BUY", "SELL"}:
        raise ValueError("INVALID_SIDE")
    values = (high, low, stop, target)
    if any(not isinstance(x, (int, float)) or isinstance(x, bool) for x in values):
        raise ValueError("NON_NUMERIC_BARRIER_OR_BAR")
    if any(not math.isfinite(x) for x in values):
        raise ValueError("NON_FINITE_BARRIER_OR_BAR")
    if low > high or min(low, high, stop, target) <= 0:
        raise ValueError("INVALID_BAR_OR_BARRIER")
    if (side == "BUY" and not stop < target) or (side == "SELL" and not target < stop):
        raise ValueError("INVALID_BARRIER_ORDER")
    if side == "BUY":
        stop_hit, target_hit = low <= stop, high >= target
    elif side == "SELL":
        stop_hit, target_hit = high >= stop, low <= target
    else:
        raise ValueError("INVALID_SIDE")
    if stop_hit and target_hit:
        return "AMBIGUOUS_PATH"
    if stop_hit:
        return "STOP_ONLY"
    if target_hit:
        return "TARGET_ONLY"
    return "NO_TOUCH"


def intervals_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    if a_start > a_end or b_start > b_end:
        raise ValueError("INVALID_INTERVAL")
    return a_start <= b_end and b_start <= a_end


def purge_training_samples(
    training: Sequence[LabelInterval], *, validation_start_ms: int,
    validation_end_ms: int,
) -> tuple[list[LabelInterval], list[LabelInterval]]:
    """Purge on label-interval overlap; feature-memory analysis remains separate."""
    if validation_start_ms > validation_end_ms:
        raise ValueError("INVALID_VALIDATION_INTERVAL")
    kept, purged = [], []
    for sample in training:
        sample.validate()
        if intervals_overlap(sample.entry_ms, sample.label_end_ms,
                             validation_start_ms, validation_end_ms):
            purged.append(sample)
        else:
            kept.append(sample)
    return kept, purged
