"""Fail-closed policy primitives for the isolated ELIA Forex Research Agent.

This module deliberately has no broker, order, MT4, or VPS integration.
It evaluates evidence and candidate geometry only; it never places trades.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import Mapping


class ModelState(str, Enum):
    THEORETICAL = "THEORETICAL"
    RESEARCH_ONLY = "RESEARCH_ONLY"
    WATCHLIST = "WATCHLIST"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class CandidateState(str, Enum):
    BLOCKED = "BLOCKED"
    RESEARCH_ONLY = "RESEARCH_ONLY"
    WATCHLIST = "WATCHLIST"
    READY_FOR_TEAM_REVIEW = "READY_FOR_TEAM_REVIEW"
    REJECTED = "REJECTED"


class PolicyError(ValueError):
    pass


@dataclass(frozen=True)
class ModelEvidence:
    model_id: str
    version: str
    state: ModelState
    gates: Mapping[str, bool]
    out_of_sample_samples: int
    cost_adjusted_expectancy: float | None
    calibration_error: float | None
    human_approved: bool = False


@dataclass(frozen=True)
class SignalCandidate:
    symbol: str
    horizon: str
    side: str
    entry: float
    stop_loss: float
    take_profit: float
    quote_timestamp_ms: int
    evaluated_at_ms: int
    source: str
    model_id: str


REQUIRED_GATES = frozenset({
    "mathematical",
    "statistical",
    "out_of_sample",
    "temporal",
    "economic_after_costs",
})
SUPPORTED_SYMBOLS = frozenset({"EURUSD", "GBPUSD", "USDJPY"})
SUPPORTED_HORIZONS = frozenset({"SCALP", "SWING", "MULTI_DAY"})
MAX_QUOTE_AGE_MS = 5_000


def model_is_approved(evidence: ModelEvidence) -> bool:
    """Approval requires every evidence gate AND explicit human approval."""
    if evidence.state is not ModelState.APPROVED or not evidence.human_approved:
        return False
    if not REQUIRED_GATES.issubset(evidence.gates):
        return False
    if not all(evidence.gates[name] is True for name in REQUIRED_GATES):
        return False
    if evidence.out_of_sample_samples <= 0:
        return False
    if evidence.cost_adjusted_expectancy is None or not isfinite(evidence.cost_adjusted_expectancy):
        return False
    if evidence.calibration_error is None or not isfinite(evidence.calibration_error):
        return False
    return True


def validate_candidate(
    candidate: SignalCandidate,
    evidence: ModelEvidence,
    *,
    now_ms: int,
    usd_jpy_pip_contract_verified: bool = False,
) -> tuple[CandidateState, tuple[str, ...]]:
    """Validate metadata and SL/TP geometry; returns a review state, never an order."""
    reasons: list[str] = []
    symbol = candidate.symbol.upper()
    side = candidate.side.upper()
    horizon = candidate.horizon.upper()

    if symbol not in SUPPORTED_SYMBOLS:
        reasons.append("UNSUPPORTED_SYMBOL")
    if horizon not in SUPPORTED_HORIZONS:
        reasons.append("UNSUPPORTED_HORIZON")
    if not candidate.source.strip():
        reasons.append("MISSING_DATA_SOURCE")
    if candidate.quote_timestamp_ms <= 0 or candidate.evaluated_at_ms <= 0:
        reasons.append("INVALID_TIMESTAMP")
    if candidate.quote_timestamp_ms > now_ms or candidate.evaluated_at_ms > now_ms:
        reasons.append("FUTURE_TIMESTAMP")
    if now_ms - candidate.quote_timestamp_ms > MAX_QUOTE_AGE_MS:
        reasons.append("STALE_QUOTE")

    for name, value in (
        ("entry", candidate.entry),
        ("stop_loss", candidate.stop_loss),
        ("take_profit", candidate.take_profit),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)) or value <= 0:
            reasons.append(f"INVALID_{name.upper()}")

    if side == "BUY" and not reasons:
        if not candidate.stop_loss < candidate.entry < candidate.take_profit:
            reasons.append("INVALID_BUY_SL_TP_GEOMETRY")
    elif side == "SELL" and not reasons:
        if not candidate.take_profit < candidate.entry < candidate.stop_loss:
            reasons.append("INVALID_SELL_SL_TP_GEOMETRY")
    elif side not in {"BUY", "SELL"}:
        reasons.append("INVALID_SIDE")

    if symbol == "USDJPY" and not usd_jpy_pip_contract_verified:
        reasons.append("USDJPY_PIP_CONTRACT_UNVERIFIED")

    if reasons:
        return CandidateState.BLOCKED, tuple(reasons)
    if evidence.state is ModelState.REJECTED:
        return CandidateState.REJECTED, ("MODEL_REJECTED",)
    if not model_is_approved(evidence):
        return CandidateState.RESEARCH_ONLY, ("MODEL_NOT_SCIENTIFICALLY_APPROVED",)
    return CandidateState.READY_FOR_TEAM_REVIEW, ("EVIDENCE_GATES_PASSED_REQUIRES_TEAM_REVIEW",)
