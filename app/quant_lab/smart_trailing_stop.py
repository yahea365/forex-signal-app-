"""ELIA QUANT SMART TRAILING STOP — isolated advisory evaluator.

This module is intentionally not imported by the signal-generation engines,
API routes, MT4 bridge, or broker execution path. It returns suggestions only;
it never changes a signal, persisted stop, or broker order.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from math import isfinite
from typing import Optional


@dataclass(frozen=True)
class TrailingInput:
    signal_id: str
    pair: str
    direction: str                 # BUY or SELL
    entry: float
    current_stop: float
    initial_stop: float
    bid: float
    ask: float
    atr: float                     # absolute price units, same timeframe as signal
    swing_low: Optional[float] = None
    swing_high: Optional[float] = None
    cost_buffer: float = 0.0       # spread + commission/swap buffer, in price units
    timeframe: str = "M15"


@dataclass(frozen=True)
class TrailingSuggestion:
    status: str
    mode: str
    signal_id: str
    pair: str
    direction: str
    current_stop: float
    suggested_stop: Optional[float]
    activation_threshold: Optional[float]
    favorable_excursion: Optional[float]
    atr: Optional[float]
    reason_codes: tuple[str, ...]
    execution_enabled: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def evaluate_trailing_suggestion(data: TrailingInput) -> TrailingSuggestion:
    """Return a conservative, monotonic, advisory-only stop proposal.

    Adaptive activation requires favorable excursion >= max(0.75 ATR, 0.75R).
    The candidate combines a 1.2 ATR volatility gap with the latest confirmed
    swing structure (0.15 ATR safety pad). A proposal must lock at least the
    supplied round-trip cost buffer. It is never sent to a broker.
    """
    base = dict(
        mode="SUGGEST_ONLY", signal_id=data.signal_id, pair=data.pair,
        direction=data.direction.upper(), current_stop=data.current_stop,
        execution_enabled=False,
    )

    def no(status: str, code: str, mfe=None, threshold=None):
        return TrailingSuggestion(
            status=status, suggested_stop=None, activation_threshold=threshold,
            favorable_excursion=mfe, atr=data.atr if _positive(data.atr) else None,
            reason_codes=(code,), **base
        )

    values = (data.entry, data.current_stop, data.initial_stop,
              data.bid, data.ask, data.atr, data.cost_buffer)
    if not all(_finite(v) for v in values) or not data.signal_id or not data.pair:
        return no("NO_SUGGESTION", "INVALID_OR_MISSING_INPUT")
    if min(data.entry, data.current_stop, data.initial_stop, data.bid,
           data.ask, data.atr) <= 0 or data.cost_buffer < 0 or data.bid > data.ask:
        return no("NO_SUGGESTION", "INVALID_PRICE_OR_COST")
    direction = data.direction.upper()
    if direction not in ("BUY", "SELL"):
        return no("NO_SUGGESTION", "UNSUPPORTED_DIRECTION")

    mark = data.bid if direction == "BUY" else data.ask
    # Fail closed if the initial stop is on the wrong side of entry, or
    # if the currently stored stop has already been loosened beyond it.
    if direction == "BUY":
        if data.initial_stop >= data.entry:
            return no("NO_SUGGESTION", "INVALID_INITIAL_STOP_SIDE")
        if data.current_stop < data.initial_stop:
            return no("NO_SUGGESTION", "CURRENT_STOP_LOOSER_THAN_INITIAL")
    else:
        if data.initial_stop <= data.entry:
            return no("NO_SUGGESTION", "INVALID_INITIAL_STOP_SIDE")
        if data.current_stop > data.initial_stop:
            return no("NO_SUGGESTION", "CURRENT_STOP_LOOSER_THAN_INITIAL")

    risk = abs(data.entry - data.initial_stop)
    if risk <= 0:
        return no("NO_SUGGESTION", "INVALID_INITIAL_RISK")
    mfe = (mark - data.entry) if direction == "BUY" else (data.entry - mark)
    threshold = max(0.75 * data.atr, 0.75 * risk)
    if mfe < threshold:
        return no("WAITING_FOR_ADAPTIVE_ACTIVATION", "FAVORABLE_MOVE_BELOW_ADAPTIVE_THRESHOLD",
                  mfe=mfe, threshold=threshold)

    pad = 0.15 * data.atr
    atr_gap = 1.20 * data.atr
    if direction == "BUY":
        if not _positive(data.swing_low):
            return no("NO_SUGGESTION", "MISSING_CONFIRMED_SWING_LOW", mfe, threshold)
        structure_stop = data.swing_low - pad
        volatility_stop = mark - atr_gap
        candidate = max(structure_stop, volatility_stop)
        candidate = min(candidate, mark - 0.05 * data.atr)  # keep below executable mark
        candidate = max(candidate, data.entry + data.cost_buffer)
        if candidate <= data.current_stop:
            return no("NO_IMPROVEMENT", "PROPOSAL_DOES_NOT_RAISE_STOP", mfe, threshold)
        if candidate >= mark:
            return no("NO_SUGGESTION", "PROPOSED_STOP_NOT_BELOW_MARK", mfe, threshold)
    else:
        if not _positive(data.swing_high):
            return no("NO_SUGGESTION", "MISSING_CONFIRMED_SWING_HIGH", mfe, threshold)
        structure_stop = data.swing_high + pad
        volatility_stop = mark + atr_gap
        candidate = min(structure_stop, volatility_stop)
        candidate = max(candidate, mark + 0.05 * data.atr)
        candidate = min(candidate, data.entry - data.cost_buffer)
        if candidate >= data.current_stop:
            return no("NO_IMPROVEMENT", "PROPOSAL_DOES_NOT_LOWER_STOP", mfe, threshold)
        if candidate <= mark:
            return no("NO_SUGGESTION", "PROPOSED_STOP_NOT_ABOVE_MARK", mfe, threshold)

    return TrailingSuggestion(
        status="SUGGESTION_READY", mode="SUGGEST_ONLY",
        signal_id=data.signal_id, pair=data.pair, direction=direction,
        current_stop=data.current_stop, suggested_stop=round(candidate, 8),
        activation_threshold=round(threshold, 8),
        favorable_excursion=round(mfe, 8), atr=round(data.atr, 8),
        reason_codes=("ADAPTIVE_PROFIT_THRESHOLD_REACHED",
                      "ATR_AND_MARKET_STRUCTURE_TRAIL",
                      "COST_BUFFER_PROTECTED",
                      "MANUAL_APPROVAL_REQUIRED"),
        execution_enabled=False,
    )


def _finite(value) -> bool:
    try:
        return isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _positive(value) -> bool:
    return _finite(value) and float(value) > 0
