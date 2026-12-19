"""Paired baseline comparison with moving-block bootstrap uncertainty.

Consumes aligned, already-realized net returns in basis points. It does not
simulate prices/fills or repair invalid upstream cost accounting. The moving
block bootstrap preserves local serial dependence approximately; block length
and sample window must be preregistered and sensitivity-tested.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
import random
from typing import Sequence


@dataclass(frozen=True)
class PairedNetOutcome:
    timestamp: str
    candidate_net_bps: float
    baseline_net_bps: float


def _utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Timestamp must be non-empty ISO-8601")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Invalid ISO-8601 timestamp") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Timestamp must include explicit timezone")
    return dt.astimezone(timezone.utc)


def compare_against_baseline(
    outcomes: Sequence[PairedNetOutcome],
    *,
    block_length: int,
    bootstrap_samples: int = 4000,
    confidence_level: float = 0.95,
    seed: int = 20261219,
    minimum_observations: int = 100,
) -> dict[str, object]:
    """Estimate candidate-minus-baseline net edge with paired moving blocks.

    Each bootstrap replicate samples contiguous blocks of paired observations
    with replacement until the original sample length is reached. The CI is
    percentile-based. The two-sided empirical p-value uses the centered null
    distribution. This is a research diagnostic, not a universal test.
    """
    if not outcomes:
        raise ValueError("Paired candidate/baseline outcomes are required")
    if block_length < 1 or block_length > len(outcomes):
        raise ValueError("block_length must be in [1, n]")
    if bootstrap_samples < 1000:
        raise ValueError("At least 1000 bootstrap samples are required")
    if not 0 < confidence_level < 1:
        raise ValueError("confidence_level must be in (0,1)")
    if minimum_observations < 2:
        raise ValueError("minimum_observations must be >= 2")

    parsed = [(_utc(row.timestamp), row) for row in outcomes]
    parsed.sort(key=lambda item: item[0])
    times = [item[0] for item in parsed]
    if len(set(times)) != len(times):
        raise ValueError("Duplicate paired timestamps")
    candidate, baseline = [], []
    for _, row in parsed:
        c, b = float(row.candidate_net_bps), float(row.baseline_net_bps)
        if not isfinite(c) or not isfinite(b):
            raise ValueError("Paired net returns must be finite")
        candidate.append(c)
        baseline.append(b)
    n = len(candidate)
    if n < minimum_observations:
        raise ValueError("INSUFFICIENT_PAIRED_BASELINE_SAMPLE")
    differences = [c - b for c, b in zip(candidate, baseline)]
    if len(set(differences)) < 2:
        raise ValueError("ZERO_VARIANCE_PAIRED_DIFFERENCES")
    observed = sum(differences) / n
    rng = random.Random(seed)
    boot_means = []
    max_start = n - block_length
    blocks_needed = (n + block_length - 1) // block_length
    for _ in range(bootstrap_samples):
        sample = []
        for _block in range(blocks_needed):
            start = rng.randint(0, max_start)
            sample.extend(differences[start:start + block_length])
        sample = sample[:n]
        boot_means.append(sum(sample) / n)
    boot_means.sort()
    alpha = 1.0 - confidence_level
    lower_index = max(0, int((alpha / 2) * bootstrap_samples))
    upper_index = min(bootstrap_samples - 1,
                      int((1 - alpha / 2) * bootstrap_samples) - 1)
    lower, upper = boot_means[lower_index], boot_means[upper_index]
    centered = [value - observed for value in boot_means]
    extreme = sum(1 for value in centered if abs(value) >= abs(observed))
    p_value = min(1.0, (extreme + 1) / (bootstrap_samples + 1))
    return {
        "n": n,
        "window_start_utc": times[0].isoformat(),
        "window_end_utc": times[-1].isoformat(),
        "candidate_mean_net_bps": sum(candidate) / n,
        "baseline_mean_net_bps": sum(baseline) / n,
        "mean_paired_net_edge_bps": observed,
        "confidence_level": confidence_level,
        "block_length": block_length,
        "bootstrap_samples": bootstrap_samples,
        "ci_lower_bps": lower,
        "ci_upper_bps": upper,
        "empirical_two_sided_p_value": p_value,
        "positive_edge_supported": lower > 0,
        "method": "PAIRED_MOVING_BLOCK_PERCENTILE_BOOTSTRAP",
        "seed": seed,
        "research_only": True,
        "limitations": [
            "Block bootstrap assumes a sufficiently stationary paired sequence within the evaluation window.",
            "Block length must be preregistered and subjected to sensitivity analysis.",
            "Percentile intervals and empirical p-values are approximate, especially in small samples.",
            "The complete hypothesis family still requires multiplicity correction.",
            "Net-return validity depends on upstream execution and transaction-cost evidence.",
        ],
    }
