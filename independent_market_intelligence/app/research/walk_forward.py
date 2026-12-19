"""Strict chronological, context-isolated research evaluation.

This module evaluates already-realized outcomes. It does not create prices,
fills, labels, or statistical significance. All returns supplied here must
already be net of the declared execution-cost model.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Sequence


SPLITS = ("TRAIN", "VALIDATION", "OOS", "HOLDOUT")
FAMILIES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")


@dataclass(frozen=True)
class PredictionOutcome:
    outcome_id: str
    family: str
    symbol: str
    session: str
    regime: str
    timestamp: str
    predicted_probability: float
    realized_win: bool
    net_return_bps: float
    split: str
    preregistration_id: str
    source_ids: tuple[str, ...]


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


def validate_rows(rows: Sequence[PredictionOutcome]) -> None:
    if not rows:
        raise ValueError("At least one outcome row is required")
    for row in rows:
        if row.family not in FAMILIES:
            raise ValueError("Unknown family")
        if not all((row.outcome_id, row.symbol, row.session, row.regime,
                    row.timestamp, row.preregistration_id, row.source_ids)):
            raise ValueError("Missing identity, context or provenance")
        if not isinstance(row.source_ids, tuple) or any(not x for x in row.source_ids):
            raise ValueError("Source provenance must be a non-empty tuple")
        if not isfinite(row.predicted_probability) or not 0 <= row.predicted_probability <= 1:
            raise ValueError("Probability outside [0,1] or non-finite")
        if not isfinite(row.net_return_bps):
            raise ValueError("Net return must be finite")
        if not isinstance(row.realized_win, bool):
            raise ValueError("realized_win must be boolean")
        if row.split not in SPLITS:
            raise ValueError("Unknown split")
        _utc(row.timestamp)


def metrics(rows: Sequence[PredictionOutcome]) -> dict[str, float | int | None]:
    """Metrics over chronological, supplied net returns (basis points)."""
    if not rows:
        return {"n": 0, "wins": 0, "losses": 0, "win_rate": 0.0,
                "net_expectancy_bps": 0.0, "total_net_return_bps": 0.0,
                "profit_factor": None, "max_drawdown_bps": 0.0,
                "brier_score": 0.0, "calibration_error": 0.0}
    ordered = sorted(rows, key=lambda row: _utc(row.timestamp))
    labels = [1.0 if row.realized_win else 0.0 for row in ordered]
    returns = [row.net_return_bps for row in ordered]
    positive = sum(value for value in returns if value > 0)
    negative = -sum(value for value in returns if value < 0)
    equity = peak = max_drawdown = 0.0
    for value in returns:
        equity += value
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)
    brier = sum((row.predicted_probability - label) ** 2
                for row, label in zip(ordered, labels)) / len(ordered)
    ece = 0.0
    for low in (0.0, .2, .4, .6, .8):
        bucket = [row for row in ordered if low <= row.predicted_probability < low + .2
                  or (low == .8 and row.predicted_probability == 1)]
        if bucket:
            avg_probability = sum(row.predicted_probability for row in bucket) / len(bucket)
            avg_label = sum(1.0 if row.realized_win else 0.0 for row in bucket) / len(bucket)
            ece += len(bucket) / len(ordered) * abs(avg_probability - avg_label)
    return {
        "n": len(ordered),
        "wins": sum(1 for value in returns if value > 0),
        "losses": sum(1 for value in returns if value < 0),
        "win_rate": sum(labels) / len(labels),
        "net_expectancy_bps": sum(returns) / len(returns),
        "total_net_return_bps": sum(returns),
        "profit_factor": positive / negative if negative > 0 else (None if positive > 0 else 0.0),
        "max_drawdown_bps": max_drawdown,
        "brier_score": brier,
        "calibration_error": ece,
    }


def evaluate_walk_forward(
    rows: Sequence[PredictionOutcome],
    minimum_oos_n: int = 100,
    minimum_holdout_n: int = 100,
    embargo_seconds: int = 0,
) -> dict[str, object]:
    """Evaluate one family/symbol/session/regime with strict chronological splits.

    A row belongs to exactly one split. The split windows must be ordered:
    TRAIN < VALIDATION < OOS < HOLDOUT. Embargo is enforced between the end of
    each earlier split and the start of the next. HOLDOUT is reported separately
    and must never be used to select or tune a candidate.
    """
    validate_rows(rows)
    if minimum_oos_n < 1 or minimum_holdout_n < 1 or embargo_seconds < 0:
        raise ValueError("Sample minima must be positive and embargo non-negative")
    contexts = {(row.family, row.symbol, row.session, row.regime) for row in rows}
    if len(contexts) != 1:
        raise ValueError("Cannot pool families or market contexts")
    ids = [row.outcome_id for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate outcome IDs")

    groups = {split: [row for row in rows if row.split == split] for split in SPLITS}
    if any(not groups[name] for name in SPLITS):
        raise ValueError("TRAIN, VALIDATION, OOS and HOLDOUT splits are all required")
    windows = {
        name: (min(_utc(row.timestamp) for row in groups[name]),
               max(_utc(row.timestamp) for row in groups[name]))
        for name in SPLITS
    }
    chronology = {}
    for earlier, later in zip(SPLITS, SPLITS[1:]):
        gap = (windows[later][0] - windows[earlier][1]).total_seconds()
        chronology[f"{earlier.lower()}_before_{later.lower()}"] = gap > 0
        if gap <= 0:
            raise ValueError(f"Temporal split overlap or reversal: {earlier}/{later}")
        if gap < embargo_seconds:
            raise ValueError(f"Embargo gap too short: {earlier}/{later}")

    split_timestamps = {
        name: {_utc(row.timestamp) for row in groups[name]} for name in SPLITS
    }
    for i, earlier in enumerate(SPLITS):
        for later in SPLITS[i + 1:]:
            if split_timestamps[earlier] & split_timestamps[later]:
                raise ValueError("Timestamp reused across evaluation splits")

    gates = {
        "train_present": True,
        "validation_present": True,
        "oos_minimum_sample": len(groups["OOS"]) >= minimum_oos_n,
        "untouched_holdout_minimum_sample": len(groups["HOLDOUT"]) >= minimum_holdout_n,
        "strict_chronological_splits": all(chronology.values()),
        "embargo_satisfied": all(
            (windows[later][0] - windows[earlier][1]).total_seconds() >= embargo_seconds
            for earlier, later in zip(SPLITS, SPLITS[1:])
        ),
        "all_preregistered": all(bool(row.preregistration_id) for row in rows),
        "all_source_provenance": all(bool(row.source_ids) for row in rows),
        "timezone_aware_timestamps": True,
    }
    return {
        "context": next(iter(contexts)),
        "train": metrics(groups["TRAIN"]),
        "validation": metrics(groups["VALIDATION"]),
        "oos": metrics(groups["OOS"]),
        "untouched_holdout": metrics(groups["HOLDOUT"]),
        "split_windows_utc": {
            name: {"start": windows[name][0].isoformat(), "end": windows[name][1].isoformat()}
            for name in SPLITS
        },
        "embargo_seconds": embargo_seconds,
        "gates": gates,
        "research_pass": all(gates.values()),
        "production_promotion": False,
        "signal_delivery_enabled": False,
        "trade_execution_enabled": False,
        "shadow_only": True,
        "limitations": [
            "Net-return correctness depends on upstream fill and cost evidence; this evaluator does not authenticate it.",
            "Temporal dependence requires block bootstrap or another dependence-aware uncertainty method.",
            "Multiple candidate/model testing requires correction across the complete preregistered hypothesis family.",
            "A positive win rate does not establish positive expectancy or acceptable tail risk.",
            "The untouched holdout must be opened once after all selection and tuning decisions are frozen.",
        ],
    }
