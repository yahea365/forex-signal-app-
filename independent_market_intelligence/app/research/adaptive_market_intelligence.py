"""Adaptive, session-aware market intelligence orchestration.

Research-only: this module produces audited decision proposals and invention
requests. It does not publish signals, route orders, or connect to production.
All timestamps, calendars, event states, and specialist assessments must be
provided by explicit upstream evidence; this module never fabricates them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from hashlib import sha256
import json
import sqlite3
from math import isfinite
from typing import Any, Mapping, Sequence


FAMILIES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")
SESSIONS = ("ASIA", "LONDON", "NEW_YORK", "OVERLAP", "OFF_HOURS")
EVENT_STATES = ("NORMAL", "PRE_EVENT", "RELEASE", "POST_EVENT")


def _aware(value: str | datetime, field_name: str) -> datetime:
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(
            str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name}_INVALID") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field_name}_TIMEZONE_REQUIRED")
    return parsed.astimezone(timezone.utc)


def _nonempty(value: Any, code: str) -> str:
    text = str(value or "").strip()
    if not text or text.upper() in {"UNKNOWN", "NONE", "NULL"}:
        raise ValueError(code)
    return text


@dataclass(frozen=True)
class CandleWindow:
    timeframe: str
    starts_at: str
    closes_at: str
    source_id: str

    def validate(self, as_of: datetime) -> None:
        start, end = _aware(self.starts_at, "CANDLE_START"), _aware(
            self.closes_at, "CANDLE_CLOSE")
        _nonempty(self.timeframe, "CANDLE_TIMEFRAME_MISSING")
        _nonempty(self.source_id, "CANDLE_CALENDAR_SOURCE_MISSING")
        if end <= start:
            raise ValueError("CANDLE_WINDOW_NOT_POSITIVE")
        if start > as_of:
            raise ValueError("CANDLE_START_IN_FUTURE")
        if end <= as_of:
            raise ValueError("CANDLE_WINDOW_ALREADY_CLOSED")


@dataclass(frozen=True)
class EconomicEvent:
    event_id: str
    title: str
    currency: str
    impact: str
    scheduled_at: str
    source_id: str
    observed_at: str
    actual: float | None = None
    forecast: float | None = None
    previous: float | None = None

    def validate(self, as_of: datetime) -> None:
        _nonempty(self.event_id, "EVENT_ID_MISSING")
        _nonempty(self.title, "EVENT_TITLE_MISSING")
        _nonempty(self.currency, "EVENT_CURRENCY_MISSING")
        if self.impact not in {"HIGH", "MEDIUM", "LOW"}:
            raise ValueError("EVENT_IMPACT_INVALID")
        _nonempty(self.source_id, "EVENT_SOURCE_MISSING")
        scheduled = _aware(self.scheduled_at, "EVENT_SCHEDULED_AT")
        observed = _aware(self.observed_at, "EVENT_OBSERVED_AT")
        if observed > as_of:
            raise ValueError("EVENT_OBSERVATION_LOOKAHEAD")
        if scheduled < as_of and self.actual is None:
            # Past events without an actual are not silently treated as released.
            raise ValueError("PAST_EVENT_ACTUAL_MISSING")


@dataclass(frozen=True)
class MarketContext:
    as_of: str
    symbol: str
    session: str
    regime: str
    event_state: str
    candles: tuple[CandleWindow, ...]
    events: tuple[EconomicEvent, ...] = ()
    macro_snapshot_id: str = ""
    cross_asset_snapshot_id: str = ""
    liquidity_snapshot_id: str = ""

    @property
    def context_id(self) -> str:
        identity = repr((self.as_of, self.symbol, self.session, self.regime,
            self.event_state, tuple((c.timeframe, c.starts_at, c.closes_at, c.source_id)
                                    for c in self.candles),
            tuple((e.event_id, e.scheduled_at, e.observed_at, e.source_id)
                  for e in self.events), self.macro_snapshot_id,
            self.cross_asset_snapshot_id, self.liquidity_snapshot_id))
        return "CTX-" + sha256(identity.encode()).hexdigest()[:20]

    def validate(self) -> None:
        now = _aware(self.as_of, "MARKET_AS_OF")
        _nonempty(self.symbol, "SYMBOL_MISSING")
        if self.session not in SESSIONS:
            raise ValueError("SESSION_UNKNOWN_OR_UNSUPPORTED")
        _nonempty(self.regime, "REGIME_MISSING")
        if self.event_state not in EVENT_STATES:
            raise ValueError("EVENT_STATE_MISSING_OR_INVALID")
        if not self.candles:
            raise ValueError("CANDLE_CALENDAR_EVIDENCE_MISSING")
        seen: set[str] = set()
        for candle in self.candles:
            candle.validate(now)
            key = candle.timeframe.upper()
            if key in seen:
                raise ValueError("DUPLICATE_CANDLE_TIMEFRAME")
            seen.add(key)
        for event in self.events:
            event.validate(now)


@dataclass(frozen=True)
class SpecialistAssessment:
    specialist_id: str
    family: str
    context_id: str
    evidence_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    direction: int  # -1 sell bias, 0 neutral, +1 buy bias
    confidence: float
    quality: float
    freshness_seconds: int
    limitations: tuple[str, ...] = ()
    facts: Mapping[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        _nonempty(self.specialist_id, "SPECIALIST_ID_MISSING")
        if self.family not in FAMILIES:
            raise ValueError("SPECIALIST_FAMILY_SCOPE_INVALID")
        _nonempty(self.context_id, "SPECIALIST_CONTEXT_ID_MISSING")
        if not self.evidence_ids or not self.source_ids:
            raise ValueError("SPECIALIST_EVIDENCE_OR_SOURCE_MISSING")
        if self.direction not in (-1, 0, 1):
            raise ValueError("SPECIALIST_DIRECTION_INVALID")
        if not 0 <= self.confidence <= 1 or not 0 <= self.quality <= 1:
            raise ValueError("SPECIALIST_SCORE_OUT_OF_RANGE")
        if self.freshness_seconds < 0:
            raise ValueError("SPECIALIST_FRESHNESS_INVALID")


@dataclass(frozen=True)
class ToolProfile:
    tool_id: str
    version: str
    family: str
    sessions: tuple[str, ...]
    event_states: tuple[str, ...]
    regimes: tuple[str, ...]
    status: str  # RESEARCH_ONLY, SHADOW_VALIDATED, APPROVED
    minimum_oos_samples: int
    oos_samples: int
    net_expectancy_bps: float
    win_rate: float
    profit_factor: float
    evidence_bundle_id: str
    known_limitations: tuple[str, ...] = ()
    approval_artifact_id: str = ""
    approval_artifact_sha256: str = ""
    approval_evaluator_id: str = ""
    approved_at: str = ""
    approval_artifact: Mapping[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        _nonempty(self.tool_id, "TOOL_ID_MISSING")
        _nonempty(self.version, "TOOL_VERSION_MISSING")
        if self.family not in FAMILIES:
            raise ValueError("TOOL_FAMILY_INVALID")
        if len(self.sessions) != 1 or any(x not in SESSIONS for x in self.sessions):
            raise ValueError("TOOL_SESSION_SCOPE_MUST_BE_ATOMIC")
        if len(self.event_states) != 1 or any(x not in EVENT_STATES for x in self.event_states):
            raise ValueError("TOOL_EVENT_SCOPE_MUST_BE_ATOMIC")
        if len(self.regimes) != 1 or not self.regimes[0]:
            raise ValueError("TOOL_REGIME_SCOPE_MUST_BE_ATOMIC")
        if self.status not in {"RESEARCH_ONLY", "SHADOW_VALIDATED", "APPROVED"}:
            raise ValueError("TOOL_STATUS_INVALID")
        if self.minimum_oos_samples < 1 or self.oos_samples < 0:
            raise ValueError("TOOL_SAMPLE_SIZE_INVALID")
        if not all(isfinite(x) for x in
                   (self.net_expectancy_bps, self.win_rate, self.profit_factor)):
            raise ValueError("TOOL_METRIC_NON_FINITE")
        if not 0 <= self.win_rate <= 1 or self.profit_factor < 0:
            raise ValueError("TOOL_METRIC_OUT_OF_RANGE")
        _nonempty(self.evidence_bundle_id, "TOOL_EVIDENCE_BUNDLE_MISSING")
        if self.status == "APPROVED":
            _nonempty(self.approval_artifact_id, "TOOL_APPROVAL_ARTIFACT_MISSING")
            _nonempty(self.approval_evaluator_id, "TOOL_APPROVAL_EVALUATOR_MISSING")
            digest = self.approval_artifact_sha256
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest.lower()):
                raise ValueError("TOOL_APPROVAL_ARTIFACT_HASH_INVALID")
            _aware(self.approved_at, "TOOL_APPROVED_AT")
            if not isinstance(self.approval_artifact, Mapping) or not self.approval_artifact:
                raise ValueError("TOOL_APPROVAL_ARTIFACT_PAYLOAD_MISSING")
            try:
                canonical = json.dumps(self.approval_artifact, sort_keys=True,
                                       separators=(",", ":"), allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise ValueError("TOOL_APPROVAL_ARTIFACT_NOT_CANONICAL_JSON") from exc
            if sha256(canonical.encode("utf-8")).hexdigest() != digest:
                raise ValueError("TOOL_APPROVAL_ARTIFACT_HASH_MISMATCH")
            expected = {
                "tool_id": self.tool_id, "version": self.version,
                "family": self.family, "sessions": list(self.sessions),
                "event_states": list(self.event_states), "regimes": list(self.regimes),
                "evidence_bundle_id": self.evidence_bundle_id, "result": "PASS",
            }
            if any(self.approval_artifact.get(key) != value
                   for key, value in expected.items()):
                raise ValueError("TOOL_APPROVAL_ARTIFACT_SCOPE_MISMATCH")

    def eligible_for(self, context: MarketContext) -> bool:
        self.validate()
        return (
            self.status == "APPROVED"
            and self.oos_samples >= self.minimum_oos_samples
            and self.family in FAMILIES
            and context.session in self.sessions
            and context.event_state in self.event_states
            and context.regime in self.regimes
            and self.net_expectancy_bps > 0
            and self.profit_factor > 1
        )


@dataclass(frozen=True)
class FamilyPolicy:
    family: str
    minimum_specialists: int = 3
    minimum_independent_sources: int = 3
    minimum_confidence: float = 0.62
    minimum_quality: float = 0.60
    maximum_specialist_freshness_seconds: int = 900
    require_approved_tool: bool = True

    def validate(self) -> None:
        if self.family not in FAMILIES:
            raise ValueError("FAMILY_POLICY_INVALID")
        if self.minimum_specialists < 1 or self.minimum_independent_sources < 1:
            raise ValueError("FAMILY_QUORUM_INVALID")
        if not 0 <= self.minimum_confidence <= 1 or not 0 <= self.minimum_quality <= 1:
            raise ValueError("FAMILY_THRESHOLD_INVALID")


@dataclass(frozen=True)
class ToolSelection:
    tool_id: str | None
    score: float
    eligible_tool_ids: tuple[str, ...]
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class InventionRequest:
    request_id: str
    family: str
    session: str
    event_state: str
    regime: str
    gap_type: str
    evidence_ids: tuple[str, ...]
    requested_capabilities: tuple[str, ...]
    reason_codes: tuple[str, ...]
    research_only: bool = True


@dataclass(frozen=True)
class FamilyDecision:
    family: str
    status: str  # RESEARCH_CANDIDATE, WATCHLIST, BLOCKED
    direction: int
    confidence: float
    quality: float
    selected_tool_id: str | None
    specialist_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    reason_codes: tuple[str, ...]
    research_only: bool = True
    signal_delivery_enabled: bool = False


@dataclass(frozen=True)
class MarketDecision:
    decision_id: str
    as_of: str
    symbol: str
    session: str
    event_state: str
    family_decisions: Mapping[str, FamilyDecision]
    invention_requests: tuple[InventionRequest, ...]
    audit: Mapping[str, Any]
    research_only: bool = True
    signal_delivery_enabled: bool = False
    order_execution_enabled: bool = False


class SessionAwareToolSelector:
    """Selects only independently approved tools within their exact declared scope."""

    def select(self, family: str, context: MarketContext,
               tools: Sequence[ToolProfile]) -> ToolSelection:
        eligible: list[ToolProfile] = []
        rejected: list[str] = []
        for tool in tools:
            try:
                tool.validate()
                if tool.family != family:
                    continue
                if tool.eligible_for(context):
                    eligible.append(tool)
                else:
                    rejected.append(f"{tool.tool_id}:SCOPE_OR_VALIDATION_NOT_MET")
            except ValueError as exc:
                rejected.append(f"{getattr(tool, 'tool_id', 'UNKNOWN')}:{exc}")
        # A conservative score rewards net expectancy and PF, with sample-size
        # saturation. Win rate is descriptive, not the optimization target.
        def score(tool: ToolProfile) -> float:
            sample_factor = min(1.0, tool.oos_samples / max(tool.minimum_oos_samples * 4, 1))
            expectancy_factor = max(0.0, min(1.0, tool.net_expectancy_bps / 20.0))
            pf_factor = max(0.0, min(1.0, (tool.profit_factor - 1.0) / 1.0))
            return sample_factor * (0.50 * expectancy_factor + 0.40 * pf_factor
                                    + 0.10 * tool.win_rate)
        ranked = sorted(eligible, key=lambda x: (score(x), x.tool_id), reverse=True)
        if not ranked:
            return ToolSelection(None, 0.0, (), tuple(rejected) or ("NO_APPROVED_TOOL_IN_SCOPE",))
        return ToolSelection(ranked[0].tool_id, score(ranked[0]),
                              tuple(x.tool_id for x in ranked), tuple(rejected))


class CentralDecisionEngineer:
    """The sole arbiter: specialists advise; the central engineer decides per family."""

    REQUIRED_SPECIALISTS = {
        "price_structure", "volatility_liquidity", "macro_indices",
        "news_events", "cross_asset", "session_calendar",
    }

    def __init__(self, policies: Sequence[FamilyPolicy] | None = None):
        supplied = policies or tuple(FamilyPolicy(f) for f in FAMILIES)
        self.policies = {p.family: p for p in supplied}
        if set(self.policies) != set(FAMILIES):
            raise ValueError("ALL_FOUR_INDEPENDENT_FAMILY_POLICIES_REQUIRED")
        for policy in self.policies.values():
            policy.validate()

    def decide(self, context: MarketContext, assessments: Sequence[SpecialistAssessment],
               tools: Sequence[ToolProfile]) -> MarketDecision:
        context.validate()
        for assessment in assessments:
            assessment.validate()
            if assessment.context_id != context.context_id:
                raise ValueError("SPECIALIST_CONTEXT_MISMATCH")
        by_family: dict[str, dict[str, SpecialistAssessment]] = {f: {} for f in FAMILIES}
        for assessment in assessments:
            scoped = by_family[assessment.family]
            if assessment.specialist_id in scoped:
                raise ValueError("DUPLICATE_SPECIALIST_ASSESSMENT")
            scoped[assessment.specialist_id] = assessment
        selector = SessionAwareToolSelector()
        family_results: dict[str, FamilyDecision] = {}
        requests: list[InventionRequest] = []
        audit: dict[str, Any] = {
            "context_validated": True,
            "specialist_count": len(assessments),
            "required_specialists_present_by_family": {},
            "family_isolation": True,
            "tool_selection_policy": "APPROVED_ONLY_EXACT_SCOPE",
        }
        for family in FAMILIES:
            policy = self.policies[family]
            tool_selection = selector.select(family, context, tools)
            family_agents = by_family[family]
            relevant = list(family_agents.values())
            audit["required_specialists_present_by_family"][family] = sorted(
                self.REQUIRED_SPECIALISTS.intersection(family_agents))
            reasons: list[str] = []
            if not self.REQUIRED_SPECIALISTS.issubset(family_agents):
                reasons.append("REQUIRED_SPECIALIST_MISSING")
            fresh = [a for a in relevant
                     if a.freshness_seconds <= policy.maximum_specialist_freshness_seconds]
            if len(fresh) < policy.minimum_specialists:
                reasons.append("INSUFFICIENT_FRESH_SPECIALISTS")
            sources = {source for a in fresh for source in a.source_ids}
            evidence_ids = tuple(sorted({e for a in fresh for e in a.evidence_ids}))
            source_ids = tuple(sorted(sources))
            if len(sources) < policy.minimum_independent_sources:
                reasons.append("INSUFFICIENT_INDEPENDENT_SOURCES")
            # Central aggregation is deliberately robust to a single loud agent:
            # median signed confidence and median quality, not a raw vote count.
            directional = [a for a in fresh if a.direction != 0]
            if directional:
                signed = sorted(a.confidence * a.direction for a in directional)
                mid = len(signed) // 2
                consensus = signed[mid] if len(signed) % 2 else (signed[mid-1] + signed[mid]) / 2
                direction = 1 if consensus > 0 else -1 if consensus < 0 else 0
                confidence = abs(consensus)
            else:
                direction, confidence = 0, 0.0
            qualities = sorted(a.quality for a in fresh)
            quality = (qualities[len(qualities)//2] if qualities else 0.0)
            if len(qualities) and len(qualities) % 2 == 0:
                quality = (qualities[len(qualities)//2-1] + qualities[len(qualities)//2]) / 2
            if direction == 0:
                reasons.append("NO_DIRECTIONAL_EDGE")
            if confidence < policy.minimum_confidence:
                reasons.append("CENTRAL_CONFIDENCE_BELOW_THRESHOLD")
            if quality < policy.minimum_quality:
                reasons.append("EVIDENCE_QUALITY_BELOW_THRESHOLD")
            if tool_selection.tool_id is None and policy.require_approved_tool:
                reasons.append("NO_APPROVED_TOOL_FOR_SESSION_EVENT_REGIME")
            if not context.macro_snapshot_id:
                reasons.append("MACRO_INDICES_SNAPSHOT_MISSING")
            if not context.cross_asset_snapshot_id:
                reasons.append("CROSS_ASSET_SNAPSHOT_MISSING")
            if not context.liquidity_snapshot_id:
                reasons.append("LIQUIDITY_SNAPSHOT_MISSING")
            status = "RESEARCH_CANDIDATE" if not reasons else (
                "WATCHLIST" if evidence_ids else "BLOCKED")
            family_results[family] = FamilyDecision(
                family, status, direction if status == "RESEARCH_CANDIDATE" else 0,
                confidence, quality, tool_selection.tool_id,
                tuple(sorted(family_agents)), evidence_ids, source_ids,
                tuple(sorted(set(reasons))))
            if tool_selection.tool_id is None:
                requests.append(self._invention_request(family, context, evidence_ids,
                    ("session_event_regime_specialist_tool",), ("NO_APPROVED_TOOL_IN_SCOPE",)))
            elif len(fresh) < policy.minimum_specialists:
                requests.append(self._invention_request(family, context, evidence_ids,
                    ("specialist_coverage_or_data_adapter",), ("SPECIALIST_COVERAGE_GAP",)))
            audit[family] = {
                "status": status, "selected_tool_id": tool_selection.tool_id,
                "eligible_tool_ids": tool_selection.eligible_tool_ids,
                "tool_rejections": tool_selection.reason_codes,
                "fresh_specialist_count": len(fresh),
                "independent_source_count": len(sources),
                "evidence_count": len(evidence_ids),
                "reason_codes": family_results[family].reason_codes,
            }
        identity = "|".join((context.as_of, context.symbol, context.session,
                             context.event_state, *(f"{k}:{v.status}:{v.direction}"
                             for k, v in sorted(family_results.items()))))
        decision_id = "MKT-" + sha256(identity.encode()).hexdigest()[:20]
        return MarketDecision(decision_id, context.as_of, context.symbol, context.session,
                              context.event_state, family_results, tuple(requests), audit)

    @staticmethod
    def _invention_request(family: str, context: MarketContext,
                           evidence_ids: tuple[str, ...], capabilities: tuple[str, ...],
                           reasons: tuple[str, ...]) -> InventionRequest:
        identity = "|".join((family, context.session, context.event_state, context.regime,
                             ",".join(evidence_ids), ",".join(capabilities), ",".join(reasons)))
        return InventionRequest("TOOL-NEED-" + sha256(identity.encode()).hexdigest()[:16],
            family, context.session, context.event_state, context.regime,
            "COVERAGE_OR_ADAPTATION_GAP", evidence_ids, capabilities, reasons)


@dataclass(frozen=True)
class ClosedToolOutcome:
    tool_id: str
    family: str
    session: str
    event_state: str
    regime: str
    closed_at: str
    net_return_bps: float
    evidence_id: str

    def validate(self) -> None:
        _nonempty(self.tool_id, "OUTCOME_TOOL_ID_MISSING")
        if self.family not in FAMILIES or self.session not in SESSIONS:
            raise ValueError("OUTCOME_SCOPE_INVALID")
        if self.event_state not in EVENT_STATES:
            raise ValueError("OUTCOME_EVENT_STATE_INVALID")
        _aware(self.closed_at, "OUTCOME_CLOSED_AT")
        if not isfinite(self.net_return_bps):
            raise ValueError("OUTCOME_NET_RETURN_INVALID")
        _nonempty(self.evidence_id, "OUTCOME_EVIDENCE_MISSING")


class AdaptiveSelfAuditor:
    """Summarizes closed, net outcomes by tool × family × session × event × regime."""

    def audit(self, outcomes: Sequence[ClosedToolOutcome]) -> dict[str, Any]:
        groups: dict[tuple[str, str, str, str, str], list[float]] = {}
        seen: set[tuple[str, str]] = set()
        for outcome in outcomes:
            outcome.validate()
            unique = (outcome.tool_id, outcome.evidence_id)
            if unique in seen:
                raise ValueError("DUPLICATE_TOOL_OUTCOME_EVIDENCE")
            seen.add(unique)
            key = (outcome.tool_id, outcome.family, outcome.session,
                   outcome.event_state, outcome.regime)
            groups.setdefault(key, []).append(outcome.net_return_bps)
        reports = []
        for key, values in sorted(groups.items()):
            wins = sum(v > 0 for v in values)
            gross_profit = sum(v for v in values if v > 0)
            gross_loss = abs(sum(v for v in values if v < 0))
            reports.append({
                "tool_id": key[0], "family": key[1], "session": key[2],
                "event_state": key[3], "regime": key[4], "n": len(values),
                "net_expectancy_bps": sum(values) / len(values),
                "win_rate": wins / len(values),
                "profit_factor": (gross_profit / gross_loss if gross_loss else
                                  float("inf") if gross_profit else 0.0),
                "research_only": True,
                "promotion_allowed": False,
            })
        return {"group_count": len(reports), "groups": reports,
                "scope_isolation": True, "outcomes_must_be_closed_and_net": True}


def required_specialist_contracts() -> tuple[str, ...]:
    """Stable contracts for upstream agents; missing agents fail closed."""
    return tuple(sorted(CentralDecisionEngineer.REQUIRED_SPECIALISTS))



def invention_request_to_gap_evidence(request: InventionRequest) -> dict[str, Any]:
    """Adapt one scoped capability gap into the existing invention-cycle input.

    The caller must invoke the invention cycle with a ResearchContext matching
    request.family/session/regime and provide preregistration plus a baseline.
    This adapter records a need; it does not invent or approve a tool.
    """
    if request.family not in FAMILIES or request.session not in SESSIONS:
        raise ValueError("INVENTION_REQUEST_SCOPE_INVALID")
    if not request.evidence_ids:
        raise ValueError("INVENTION_REQUEST_EVIDENCE_MISSING")
    if not request.request_id or not request.requested_capabilities:
        raise ValueError("INVENTION_REQUEST_ID_OR_CAPABILITY_MISSING")
    description = (
        f"Adaptive market intelligence gap {request.request_id}: "
        f"{request.gap_type} for {request.family}/{request.session}/"
        f"{request.event_state}/{request.regime}; requested capabilities: "
        f"{', '.join(request.requested_capabilities)}"
    )
    return {
        "evidence_ids": list(request.evidence_ids),
        "provenance": {
            "origin": "adaptive_market_intelligence",
            "request_id": request.request_id,
            "family": request.family,
            "session": request.session,
            "event_state": request.event_state,
            "regime": request.regime,
        },
        "unresolved_scientific_gaps": [{
            "description": description,
            "severity": 0.7,
            "target": "Develop and independently validate the requested capability",
            "request_id": request.request_id,
            "requested_capabilities": list(request.requested_capabilities),
            "reason_codes": list(request.reason_codes),
        }],
    }



class SQLiteToolOutcomeMemory:
    """Append-only persistent memory for closed, net tool outcomes.

    Performance is recalculated only inside the exact tool × family × session ×
    event-state × regime scope. A refreshed summary never auto-approves a tool.
    """

    def __init__(self, database_path: str = ":memory:"):
        self._db = sqlite3.connect(database_path)
        self._db.row_factory = sqlite3.Row
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS adaptive_tool_outcomes (
                tool_id TEXT NOT NULL,
                family TEXT NOT NULL,
                session TEXT NOT NULL,
                event_state TEXT NOT NULL,
                regime TEXT NOT NULL,
                closed_at TEXT NOT NULL,
                net_return_bps REAL NOT NULL,
                evidence_id TEXT NOT NULL,
                PRIMARY KEY (tool_id, evidence_id)
            )
        """)
        self._db.executescript("""
            CREATE TRIGGER IF NOT EXISTS adaptive_tool_outcomes_no_update
            BEFORE UPDATE ON adaptive_tool_outcomes
            BEGIN SELECT RAISE(ABORT, 'ADAPTIVE_OUTCOME_MEMORY_APPEND_ONLY'); END;
            CREATE TRIGGER IF NOT EXISTS adaptive_tool_outcomes_no_delete
            BEFORE DELETE ON adaptive_tool_outcomes
            BEGIN SELECT RAISE(ABORT, 'ADAPTIVE_OUTCOME_MEMORY_APPEND_ONLY'); END;
        """)
        self._db.commit()

    def append(self, outcome: ClosedToolOutcome) -> None:
        outcome.validate()
        try:
            self._db.execute("""
                INSERT INTO adaptive_tool_outcomes
                (tool_id, family, session, event_state, regime, closed_at,
                 net_return_bps, evidence_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (outcome.tool_id, outcome.family, outcome.session,
                  outcome.event_state, outcome.regime, outcome.closed_at,
                  outcome.net_return_bps, outcome.evidence_id))
            self._db.commit()
        except sqlite3.IntegrityError as exc:
            self._db.rollback()
            raise ValueError("DUPLICATE_TOOL_OUTCOME_EVIDENCE") from exc

    def outcomes(self) -> tuple[ClosedToolOutcome, ...]:
        rows = self._db.execute("""
            SELECT tool_id, family, session, event_state, regime, closed_at,
                   net_return_bps, evidence_id
            FROM adaptive_tool_outcomes ORDER BY closed_at, tool_id, evidence_id
        """).fetchall()
        return tuple(ClosedToolOutcome(
            row["tool_id"], row["family"], row["session"], row["event_state"],
            row["regime"], row["closed_at"], float(row["net_return_bps"]),
            row["evidence_id"]) for row in rows)

    def audit(self) -> dict[str, Any]:
        return AdaptiveSelfAuditor().audit(self.outcomes())

    def refresh_profile_metrics(self, profile: ToolProfile) -> dict[str, Any]:
        profile.validate()
        row = self._db.execute("""
            SELECT COUNT(*) AS n,
                   AVG(net_return_bps) AS expectancy,
                   SUM(CASE WHEN net_return_bps > 0 THEN 1 ELSE 0 END) AS wins,
                   SUM(CASE WHEN net_return_bps > 0 THEN net_return_bps ELSE 0 END) AS gains,
                   ABS(SUM(CASE WHEN net_return_bps < 0 THEN net_return_bps ELSE 0 END)) AS losses
            FROM adaptive_tool_outcomes
            WHERE tool_id = ? AND family = ? AND session = ?
              AND event_state = ? AND regime = ?
        """, (profile.tool_id, profile.family, profile.sessions[0],
              profile.event_states[0], profile.regimes[0])).fetchone()
        n = int(row["n"])
        if n == 0:
            return {"tool_id": profile.tool_id, "scope": {
                "family": profile.family, "session": profile.sessions[0],
                "event_state": profile.event_states[0], "regime": profile.regimes[0]},
                "sample_size": 0, "evaluation_state": "NEEDS_MORE_DATA",
                "promotion_allowed": False}
        losses = float(row["losses"] or 0.0)
        gains = float(row["gains"] or 0.0)
        return {
            "tool_id": profile.tool_id,
            "scope": {"family": profile.family, "session": profile.sessions[0],
                      "event_state": profile.event_states[0], "regime": profile.regimes[0]},
            "sample_size": n,
            "net_expectancy_bps": float(row["expectancy"]),
            "win_rate": int(row["wins"]) / n,
            "profit_factor": gains / losses if losses else (float("inf") if gains else 0.0),
            "evaluation_state": ("READY_FOR_INDEPENDENT_REEVALUATION"
                                 if n >= profile.minimum_oos_samples else "NEEDS_MORE_DATA"),
            "promotion_allowed": False,
            "source": "append_only_closed_outcome_memory",
        }

    def close(self) -> None:
        self._db.close()
