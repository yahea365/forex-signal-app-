"""Steps 101-110: research governance and forward-paper controls.

This module separates training/validation research from a locked final test.
It does not generate trade signals, connect to brokers, or place orders.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from hashlib import sha256
from typing import Any
import json
import math
import random


@dataclass(frozen=True)
class ChronologicalSplit:
    train_start_ms: int
    train_end_ms: int
    validation_start_ms: int
    validation_end_ms: int
    test_start_ms: int
    test_end_ms: int

    def __post_init__(self) -> None:
        values = (self.train_start_ms, self.train_end_ms, self.validation_start_ms,
                  self.validation_end_ms, self.test_start_ms, self.test_end_ms)
        if any(isinstance(v, bool) or not isinstance(v, int) for v in values):
            raise ValueError("split boundaries must be integer milliseconds")
        if not (self.train_start_ms < self.train_end_ms <= self.validation_start_ms <
                self.validation_end_ms <= self.test_start_ms < self.test_end_ms):
            raise ValueError("splits must be chronological, non-overlapping and non-empty")

    def classify(self, timestamp_ms: int) -> str:
        if self.train_start_ms <= timestamp_ms < self.train_end_ms:
            return "TRAIN"
        if self.validation_start_ms <= timestamp_ms < self.validation_end_ms:
            return "VALIDATION"
        if self.test_start_ms <= timestamp_ms < self.test_end_ms:
            return "LOCKED_TEST"
        return "OUTSIDE"


@dataclass(frozen=True)
class CandidateManifest:
    strategy_id: str
    version: str
    code_revision: str
    parameters: dict[str, Any]

    def canonical_json(self) -> str:
        if not self.strategy_id.strip() or not self.version.strip() or not self.code_revision.strip():
            raise ValueError("strategy_id, version and code_revision are required")
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False)

    def fingerprint(self) -> str:
        return sha256(self.canonical_json().encode("utf-8")).hexdigest()


def _metrics(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "net": 0.0, "mean": None, "profit_factor": None,
                "max_drawdown": 0.0, "positive": 0}
    if any(not math.isfinite(x) for x in values):
        raise ValueError("returns must be finite")
    wins = sum(x for x in values if x > 0)
    losses = -sum(x for x in values if x < 0)
    pf = wins / losses if losses else ("INF" if wins else None)
    curve = peak = dd = 0.0
    for x in values:
        curve += x
        peak = max(peak, curve)
        dd = max(dd, peak - curve)
    return {"n": len(values), "net": round(sum(values), 6),
            "mean": round(sum(values) / len(values), 6),
            "profit_factor": round(pf, 4) if isinstance(pf, float) else pf,
            "max_drawdown": round(dd, 6), "positive": sum(x > 0 for x in values)}


def bootstrap_mean_interval(values: list[float], *, iterations: int = 2000,
                            confidence: float = 0.95, seed: int = 20261205) -> dict[str, Any]:
    """Deterministic percentile bootstrap for mean return; descriptive only."""
    if not values or any(not math.isfinite(float(x)) for x in values):
        raise ValueError("finite, non-empty validation returns are required")
    if isinstance(iterations, bool) or iterations < 200:
        raise ValueError("iterations must be >= 200")
    if not 0.5 < confidence < 1:
        raise ValueError("confidence must be between 0.5 and 1")
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(rng.choice(values) for _ in range(n)) / n for _ in range(iterations))
    alpha = (1 - confidence) / 2
    lo = means[int(alpha * (iterations - 1))]
    hi = means[int((1 - alpha) * (iterations - 1))]
    return {"confidence": confidence, "iterations": iterations,
            "mean": round(sum(values) / n, 6), "lower": round(lo, 6),
            "upper": round(hi, 6), "seed": seed,
            "warning": "Bootstrap interval is descriptive; serial dependence and regime shifts may invalidate iid assumptions."}


def evaluate_validation_candidate(*, manifest: CandidateManifest,
                                  folds: list[dict[str, Any]],
                                  cost_stress: dict[float, list[float]],
                                  required_cost_pips: float = 0.5,
                                  min_trades: int = 80,
                                  min_positive_folds: int = 4,
                                  min_profit_factor: float = 1.10) -> dict[str, Any]:
    """Evaluate frozen candidate on chronological validation folds only."""
    manifest_hash = manifest.fingerprint()
    if not isinstance(folds, list) or len(folds) < 4:
        raise ValueError("at least four chronological validation folds are required")
    normalized: list[dict[str, Any]] = []
    previous_end = None
    for fold in folds:
        start, end = int(fold["start_ms"]), int(fold["end_ms"])
        if start >= end or (previous_end is not None and start < previous_end):
            raise ValueError("validation folds must be chronological and non-overlapping")
        values = [float(x) for x in fold["net_returns"]]
        if not values or any(not math.isfinite(x) for x in values):
            raise ValueError("each validation fold needs finite non-empty returns")
        normalized.append({"start_ms": start, "end_ms": end, "returns": values})
        previous_end = end
    flat = [x for f in normalized for x in f["returns"]]
    base = _metrics(flat)
    fold_stats = [_metrics(f["returns"]) for f in normalized]
    positive = sum(x["net"] > 0 for x in fold_stats)
    if required_cost_pips not in cost_stress:
        raise ValueError("required cost-stress scenario is missing")
    stressed = [float(x) for x in cost_stress[required_cost_pips]]
    if len(stressed) != len(flat) or any(not math.isfinite(x) for x in stressed):
        raise ValueError("cost stress must match validation trade count and be finite")
    stress_stats = _metrics(stressed)
    reasons = []
    if base["n"] < min_trades:
        reasons.append("INSUFFICIENT_VALIDATION_TRADES")
    if positive < min_positive_folds:
        reasons.append("INSUFFICIENT_POSITIVE_VALIDATION_FOLDS")
    pf = base["profit_factor"]
    if pf != "INF" and (not isinstance(pf, (int, float)) or pf < min_profit_factor):
        reasons.append("VALIDATION_PROFIT_FACTOR_BELOW_THRESHOLD")
    spf = stress_stats["profit_factor"]
    if stress_stats["net"] <= 0 or (spf != "INF" and
            (not isinstance(spf, (int, float)) or spf < 1.0)):
        reasons.append("COST_STRESS_NOT_PROFITABLE")
    return {
        "status": "VALIDATION_CANDIDATE" if not reasons else "VALIDATION_REJECT",
        "reasons": reasons, "candidate_fingerprint": manifest_hash,
        "base_validation": base, "cost_stress_validation": stress_stats,
        "validation_folds": fold_stats, "positive_validation_folds": positive,
        "locked_test_accessed": False, "approved_for_live": False,
        "signal_eligible": False, "execution_enabled": False,
        "warning": "Validation status is not a final-test pass or permission to issue live signals."
    }


class ForwardPaperLedger:
    """Append-only in-memory ledger for signal observations; no order functions."""
    def __init__(self) -> None:
        self._rows: list[dict[str, Any]] = []
        self._ids: set[str] = set()
        self._last_ts: int | None = None

    def record(self, *, observation_id: str, timestamp_ms: int,
               symbol: str, status: str, candidate_fingerprint: str) -> None:
        if not observation_id or observation_id in self._ids:
            raise ValueError("observation_id must be unique and non-empty")
        if isinstance(timestamp_ms, bool) or not isinstance(timestamp_ms, int):
            raise ValueError("timestamp_ms must be integer milliseconds")
        if self._last_ts is not None and timestamp_ms < self._last_ts:
            raise ValueError("paper observations must be chronological")
        if status not in {"WAIT", "CANDIDATE", "INVALID_DATA", "EXPIRED", "CANCELLED"}:
            raise ValueError("unsupported paper observation status")
        if not symbol or not candidate_fingerprint:
            raise ValueError("symbol and candidate fingerprint are required")
        self._rows.append({"observation_id": observation_id, "timestamp_ms": timestamp_ms,
                           "symbol": symbol, "status": status,
                           "candidate_fingerprint": candidate_fingerprint})
        self._ids.add(observation_id)
        self._last_ts = timestamp_ms

    def snapshot(self) -> dict[str, Any]:
        return {"count": len(self._rows), "rows": list(self._rows),
                "orders_sent": 0, "execution_enabled": False}
