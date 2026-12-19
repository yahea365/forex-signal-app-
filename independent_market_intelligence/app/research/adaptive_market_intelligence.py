"""Adaptive, session-aware market intelligence orchestration.

Research-only: this module produces audited decision proposals and invention
requests. It does not publish signals, route orders, or connect to production.
All timestamps, calendars, event states, and specialist assessments must be
provided by explicit upstream evidence; this module never fabricates them.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from hashlib import sha256
import json
import sqlite3
from math import ceil, isfinite, log, sqrt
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
    surprise_std: float | None = None
    # Effect of a positive actual-vs-forecast surprise on this currency:
    # +1 supportive, -1 adverse, 0 economically neutral, None unmapped.
    currency_effect_sign: int | None = None
    category: str = "GENERAL"

    def validate(self, as_of: datetime) -> None:
        _nonempty(self.event_id, "EVENT_ID_MISSING")
        _nonempty(self.title, "EVENT_TITLE_MISSING")
        _nonempty(self.currency, "EVENT_CURRENCY_MISSING")
        if not self.category or self.category != self.category.upper():
            raise ValueError("EVENT_CATEGORY_INVALID")
        if self.impact not in {"HIGH", "MEDIUM", "LOW"}:
            raise ValueError("EVENT_IMPACT_INVALID")
        _nonempty(self.source_id, "EVENT_SOURCE_MISSING")
        scheduled = _aware(self.scheduled_at, "EVENT_SCHEDULED_AT")
        observed = _aware(self.observed_at, "EVENT_OBSERVED_AT")
        if observed > as_of:
            raise ValueError("EVENT_OBSERVATION_LOOKAHEAD")
        for field_name in ("actual", "forecast", "previous"):
            value = getattr(self, field_name)
            if value is not None and not isfinite(float(value)):
                raise ValueError(f"EVENT_{field_name.upper()}_NON_FINITE")
        if self.surprise_std is not None and (
            not isfinite(float(self.surprise_std)) or float(self.surprise_std) <= 0
        ):
            raise ValueError("EVENT_SURPRISE_SCALE_INVALID")
        if self.currency_effect_sign not in (None, -1, 0, 1):
            raise ValueError("EVENT_CURRENCY_EFFECT_SIGN_INVALID")
        if self.actual is not None and self.forecast is not None and observed < scheduled:
            raise ValueError("EVENT_ACTUAL_OBSERVED_BEFORE_SCHEDULED_TIME")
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
    session_calendar_snapshot_id: str = ""
    session_calendar_source_ids: tuple[str, ...] = ()
    event_calendar_snapshot_id: str = ""
    event_calendar_source_ids: tuple[str, ...] = ()
    event_revision_ids: tuple[str, ...] = ()
    event_ledger_snapshot_id: str = ""
    event_relevance_profile_id: str = ""
    event_relevance_profile_version: str = ""
    event_relevant_currencies: tuple[str, ...] = ()
    event_relevant_categories: tuple[str, ...] = ()
    event_relevant_impacts: tuple[str, ...] = ()

    @property
    def context_id(self) -> str:
        identity = repr((self.as_of, self.symbol, self.session, self.regime,
            self.event_state, tuple((c.timeframe, c.starts_at, c.closes_at, c.source_id)
                                    for c in self.candles),
            tuple((e.event_id, e.scheduled_at, e.observed_at, e.source_id,
                   e.impact, e.actual, e.forecast, e.previous, e.surprise_std,
                   e.currency_effect_sign, e.category)
                  for e in self.events), self.macro_snapshot_id,
            self.cross_asset_snapshot_id, self.liquidity_snapshot_id,
            self.session_calendar_snapshot_id, self.session_calendar_source_ids,
            self.event_calendar_snapshot_id, self.event_calendar_source_ids,
            self.event_revision_ids, self.event_ledger_snapshot_id,
            self.event_relevance_profile_id, self.event_relevance_profile_version,
            self.event_relevant_currencies, self.event_relevant_categories,
            self.event_relevant_impacts))
        return "CTX-" + sha256(identity.encode()).hexdigest()[:20]

    def validate(self) -> None:
        now = _aware(self.as_of, "MARKET_AS_OF")
        _nonempty(self.symbol, "SYMBOL_MISSING")
        if self.session not in SESSIONS:
            raise ValueError("SESSION_UNKNOWN_OR_UNSUPPORTED")
        _nonempty(self.regime, "REGIME_MISSING")
        if self.event_state not in EVENT_STATES:
            raise ValueError("EVENT_STATE_MISSING_OR_INVALID")
        if bool(self.session_calendar_snapshot_id) != bool(self.session_calendar_source_ids):
            raise ValueError("SESSION_CALENDAR_SNAPSHOT_PROVENANCE_INCOMPLETE")
        if bool(self.event_calendar_snapshot_id) != bool(self.event_calendar_source_ids):
            raise ValueError("EVENT_CALENDAR_SNAPSHOT_PROVENANCE_INCOMPLETE")
        if self.event_revision_ids and not self.event_ledger_snapshot_id:
            raise ValueError("EVENT_LEDGER_SNAPSHOT_PROVENANCE_INCOMPLETE")
        if bool(self.event_relevance_profile_id) != bool(self.event_relevance_profile_version):
            raise ValueError("EVENT_RELEVANCE_PROFILE_PROVENANCE_INCOMPLETE")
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
class InstrumentEventRelevanceProfile:
    """Explicit event-to-instrument exposure map; never inferred from symbol text."""
    symbol: str
    asset_class: str
    relevant_currencies: tuple[str, ...]
    impact_levels: tuple[str, ...]
    source_id: str
    version: str
    event_categories: tuple[str, ...] = ()
    approval_artifact_id: str = ""
    approval_artifact_sha256: str = ""
    reviewer_id: str = ""
    approved_at: str = ""
    approval_artifact: Mapping[str, Any] = field(default_factory=dict)

    def validate(self, require_approval: bool = False) -> None:
        _nonempty(self.symbol, "EVENT_PROFILE_SYMBOL_MISSING")
        if self.asset_class not in {
            "FX", "INDEX", "EQUITY", "BOND", "METAL", "ENERGY",
            "COMMODITY", "CRYPTO", "OTHER",
        }:
            raise ValueError("EVENT_PROFILE_ASSET_CLASS_INVALID")
        if not self.relevant_currencies or any(
            not str(value).strip() or str(value).upper() != str(value)
            for value in self.relevant_currencies
        ):
            raise ValueError("EVENT_PROFILE_CURRENCIES_INVALID")
        if len(set(self.relevant_currencies)) != len(self.relevant_currencies):
            raise ValueError("EVENT_PROFILE_CURRENCIES_DUPLICATED")
        if not self.impact_levels or any(
            value not in {"HIGH", "MEDIUM", "LOW"} for value in self.impact_levels
        ):
            raise ValueError("EVENT_PROFILE_IMPACT_LEVELS_INVALID")
        if any(not value or value != value.upper() for value in self.event_categories):
            raise ValueError("EVENT_PROFILE_CATEGORIES_INVALID")
        if len(set(self.event_categories)) != len(self.event_categories):
            raise ValueError("EVENT_PROFILE_CATEGORIES_DUPLICATED")
        _nonempty(self.source_id, "EVENT_PROFILE_SOURCE_MISSING")
        _nonempty(self.version, "EVENT_PROFILE_VERSION_MISSING")
        approval_fields = (self.approval_artifact_id, self.approval_artifact_sha256,
                           self.reviewer_id, self.approved_at)
        if require_approval and not all(str(value).strip() for value in approval_fields):
            raise ValueError("EVENT_RELEVANCE_PROFILE_APPROVAL_REQUIRED")
        if any(str(value).strip() for value in approval_fields):
            if not all(str(value).strip() for value in approval_fields):
                raise ValueError("EVENT_RELEVANCE_PROFILE_APPROVAL_INCOMPLETE")
            _aware(self.approved_at, "EVENT_RELEVANCE_PROFILE_APPROVED_AT")
            if not isinstance(self.approval_artifact, Mapping) or not self.approval_artifact:
                raise ValueError("EVENT_RELEVANCE_PROFILE_APPROVAL_PAYLOAD_MISSING")
            try:
                canonical = json.dumps(self.approval_artifact, sort_keys=True,
                                       separators=(",", ":"), allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise ValueError("EVENT_RELEVANCE_PROFILE_APPROVAL_NOT_CANONICAL_JSON") from exc
            if sha256(canonical.encode("utf-8")).hexdigest() != self.approval_artifact_sha256:
                raise ValueError("EVENT_RELEVANCE_PROFILE_APPROVAL_HASH_MISMATCH")
            identity = repr((self.symbol, self.asset_class, self.relevant_currencies,
                             self.impact_levels, self.source_id, self.version,
                             self.event_categories))
            expected_profile_id = "EVREL-" + sha256(identity.encode()).hexdigest()[:20]
            expected = {
                "profile_id": expected_profile_id, "symbol": self.symbol,
                "asset_class": self.asset_class,
                "relevant_currencies": list(self.relevant_currencies),
                "impact_levels": list(self.impact_levels),
                "event_categories": list(self.event_categories),
                "source_id": self.source_id, "version": self.version,
                "approval_artifact_id": self.approval_artifact_id,
                "reviewer_id": self.reviewer_id, "approved_at": self.approved_at,
                "result": "PASS",
            }
            required_research_lineage = (
                "evaluator_id", "evaluation_id", "evidence_bundle_id",
                "preregistration_id", "baseline_id",
            )
            if any(not str(self.approval_artifact.get(key, "")).strip()
                   for key in required_research_lineage):
                raise ValueError("EVENT_RELEVANCE_PROFILE_RESEARCH_LINEAGE_MISSING")
            if self.approval_artifact.get("evaluator_id") == self.reviewer_id:
                raise ValueError("EVENT_RELEVANCE_PROFILE_REVIEW_NOT_INDEPENDENT")
            try:
                oos_n = int(self.approval_artifact.get("oos_sample_size", 0))
                minimum_n = int(self.approval_artifact.get("minimum_oos_samples", 0))
            except (TypeError, ValueError) as exc:
                raise ValueError("EVENT_RELEVANCE_PROFILE_OOS_SAMPLE_INVALID") from exc
            if minimum_n < 1 or oos_n < minimum_n:
                raise ValueError("EVENT_RELEVANCE_PROFILE_OOS_SAMPLE_INSUFFICIENT")
            expected.update({
                "evaluator_id": self.approval_artifact.get("evaluator_id"),
                "evaluation_id": self.approval_artifact.get("evaluation_id"),
                "evidence_bundle_id": self.approval_artifact.get("evidence_bundle_id"),
                "preregistration_id": self.approval_artifact.get("preregistration_id"),
                "baseline_id": self.approval_artifact.get("baseline_id"),
                "oos_sample_size": oos_n,
                "minimum_oos_samples": minimum_n,
            })
            if any(self.approval_artifact.get(key) != value
                   for key, value in expected.items()):
                raise ValueError("EVENT_RELEVANCE_PROFILE_APPROVAL_SCOPE_MISMATCH")
        elif require_approval:
            raise ValueError("EVENT_RELEVANCE_PROFILE_APPROVAL_REQUIRED")

    @property
    def profile_id(self) -> str:
        self.validate()
        identity = repr((self.symbol, self.asset_class, self.relevant_currencies,
                         self.impact_levels, self.source_id, self.version,
                         self.event_categories))
        return "EVREL-" + sha256(identity.encode()).hexdigest()[:20]


@dataclass(frozen=True)
class EventStateSnapshot:
    """A time-bound, source-bound classification of the economic news regime."""
    as_of: str
    state: str
    event_ids: tuple[str, ...]
    trigger_event_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    impacts_considered: tuple[str, ...]
    pre_event_minutes: int
    release_window_minutes: int
    post_event_minutes: int
    calendar_complete: bool
    verified: bool = True
    revision_ids: tuple[str, ...] = ()
    ledger_snapshot_id: str = ""
    symbol: str = ""
    relevance_profile_id: str = ""
    relevance_profile_version: str = ""
    event_categories_considered: tuple[str, ...] = ()
    relevant_currencies: tuple[str, ...] = ()

    @property
    def snapshot_id(self) -> str:
        payload = {
            "as_of": self.as_of, "state": self.state,
            "event_ids": list(self.event_ids),
            "trigger_event_ids": list(self.trigger_event_ids),
            "source_ids": list(self.source_ids),
            "impacts_considered": list(self.impacts_considered),
            "pre_event_minutes": self.pre_event_minutes,
            "release_window_minutes": self.release_window_minutes,
            "post_event_minutes": self.post_event_minutes,
            "calendar_complete": self.calendar_complete,
            "revision_ids": list(self.revision_ids),
            "ledger_snapshot_id": self.ledger_snapshot_id,
            "symbol": self.symbol,
            "relevance_profile_id": self.relevance_profile_id,
            "relevance_profile_version": self.relevance_profile_version,
            "event_categories_considered": list(self.event_categories_considered),
            "relevant_currencies": list(self.relevant_currencies),
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return "EVT-" + sha256(canonical.encode()).hexdigest()[:24]


def classify_event_state(
    as_of: str | datetime,
    events: Sequence[EconomicEvent],
    calendar_source_ids: Sequence[str],
    relevant_currencies: Sequence[str] | None = None,
    impacts: Sequence[str] = ("HIGH",),
    pre_event_minutes: int = 30,
    release_window_minutes: int = 2,
    post_event_minutes: int = 30,
    calendar_complete: bool = True,
    revision_ids: Sequence[str] = (),
    ledger_snapshot_id: str = "",
    event_categories: Sequence[str] | None = None,
) -> EventStateSnapshot:
    """Derive NORMAL/PRE_EVENT/RELEASE/POST_EVENT from explicit event timestamps.

    The default policy uses high-impact events only. Event actuals become usable
    only at/after their recorded observation time. No scheduled/actual time is
    inferred. The caller must attest calendar completeness and provide source IDs.
    """
    now = _aware(as_of, "EVENT_STATE_AS_OF")
    if not calendar_complete:
        raise ValueError("EVENT_CALENDAR_COMPLETENESS_UNCONFIRMED")
    if not calendar_source_ids or any(not str(x).strip() for x in calendar_source_ids):
        raise ValueError("EVENT_CALENDAR_SOURCE_MISSING")
    if min(pre_event_minutes, release_window_minutes, post_event_minutes) < 0:
        raise ValueError("EVENT_STATE_WINDOW_INVALID")
    if not impacts or any(value not in {"HIGH", "MEDIUM", "LOW"} for value in impacts):
        raise ValueError("EVENT_STATE_IMPACT_FILTER_INVALID")
    categories = ({str(value).upper() for value in event_categories}
                  if event_categories is not None else None)
    if categories is not None and (not categories or any(not value for value in categories)):
        raise ValueError("EVENT_STATE_CATEGORY_FILTER_INVALID")
    currencies = ({str(value).upper() for value in relevant_currencies}
                  if relevant_currencies is not None else None)
    if currencies is not None and not currencies:
        raise ValueError("EVENT_RELEVANT_CURRENCY_FILTER_EMPTY")
    relevant: list[EconomicEvent] = []
    release: list[str] = []
    pre: list[str] = []
    post: list[str] = []
    for event in events:
        event.validate(now)
        if event.impact not in impacts:
            continue
        if categories is not None and event.category not in categories:
            continue
        if currencies is not None and event.currency.upper() not in currencies:
            continue
        relevant.append(event)
        scheduled = _aware(event.scheduled_at, "EVENT_SCHEDULED_AT")
        observed = _aware(event.observed_at, "EVENT_OBSERVED_AT")
        if event.actual is not None:
            elapsed = (now - observed).total_seconds() / 60.0
            if 0 <= elapsed <= release_window_minutes:
                release.append(event.event_id)
            elif 0 <= elapsed <= post_event_minutes:
                post.append(event.event_id)
        else:
            minutes_until = (scheduled - now).total_seconds() / 60.0
            if 0 <= minutes_until <= pre_event_minutes:
                pre.append(event.event_id)
    if release:
        state, triggers = "RELEASE", release
    elif pre:
        state, triggers = "PRE_EVENT", pre
    elif post:
        state, triggers = "POST_EVENT", post
    else:
        state, triggers = "NORMAL", []
    sources = sorted(set(str(x).strip() for x in calendar_source_ids) |
                     {event.source_id for event in relevant})
    return EventStateSnapshot(
        now.isoformat(), state,
        tuple(sorted(event.event_id for event in events)),
        tuple(sorted(triggers)), tuple(sources), tuple(sorted(set(impacts))),
        pre_event_minutes, release_window_minutes, post_event_minutes,
        calendar_complete, True, tuple(sorted(revision_ids)), ledger_snapshot_id,
        "", "", "", tuple(sorted(categories)) if categories is not None else (),
        tuple(sorted(currencies)) if currencies is not None else ())


def classify_event_state_for_instrument(
    as_of: str | datetime,
    events: Sequence[EconomicEvent],
    calendar_source_ids: Sequence[str],
    profile: InstrumentEventRelevanceProfile,
    *,
    pre_event_minutes: int = 30,
    release_window_minutes: int = 2,
    post_event_minutes: int = 30,
    revision_ids: Sequence[str] = (),
    ledger_snapshot_id: str = "",
) -> EventStateSnapshot:
    """Classify news only through an explicitly versioned instrument exposure map."""
    profile.validate(require_approval=True)
    snapshot = classify_event_state(
        as_of, events, calendar_source_ids,
        relevant_currencies=profile.relevant_currencies,
        impacts=profile.impact_levels,
        pre_event_minutes=pre_event_minutes,
        release_window_minutes=release_window_minutes,
        post_event_minutes=post_event_minutes,
        calendar_complete=True,
        revision_ids=revision_ids,
        ledger_snapshot_id=ledger_snapshot_id,
        event_categories=profile.event_categories or None,
    )
    return replace(snapshot, symbol=profile.symbol,
                   relevance_profile_id=profile.profile_id,
                   relevance_profile_version=profile.version)


def bind_event_state_snapshot(context: MarketContext,
                              snapshot: EventStateSnapshot) -> MarketContext:
    """Bind event classification to the exact market snapshot and event ledger."""
    if _aware(context.as_of, "MARKET_AS_OF") != _aware(snapshot.as_of, "EVENT_STATE_AS_OF"):
        raise ValueError("EVENT_STATE_AS_OF_MISMATCH")
    if snapshot.symbol and snapshot.symbol != context.symbol:
        raise ValueError("EVENT_RELEVANCE_PROFILE_SYMBOL_MISMATCH")
    if not snapshot.verified or not snapshot.calendar_complete or not snapshot.source_ids:
        raise ValueError("EVENT_STATE_SNAPSHOT_UNVERIFIED")
    context_event_ids = tuple(sorted(event.event_id for event in context.events))
    if context_event_ids != snapshot.event_ids:
        raise ValueError("EVENT_STATE_EVENT_LEDGER_MISMATCH")
    bound = replace(context, event_state=snapshot.state,
        event_calendar_snapshot_id=snapshot.snapshot_id,
        event_calendar_source_ids=snapshot.source_ids,
        event_revision_ids=snapshot.revision_ids,
        event_ledger_snapshot_id=snapshot.ledger_snapshot_id,
        event_relevance_profile_id=snapshot.relevance_profile_id,
        event_relevance_profile_version=snapshot.relevance_profile_version,
        event_relevant_currencies=snapshot.relevant_currencies,
        event_relevant_categories=snapshot.event_categories_considered,
        event_relevant_impacts=snapshot.impacts_considered)
    bound.validate()
    return bound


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
    symbol: str = ""
    approval_artifact_id: str = ""
    approval_artifact_sha256: str = ""
    approval_evaluator_id: str = ""
    approved_at: str = ""
    approval_artifact: Mapping[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        _nonempty(self.tool_id, "TOOL_ID_MISSING")
        _nonempty(self.version, "TOOL_VERSION_MISSING")
        _nonempty(self.symbol, "TOOL_SYMBOL_SCOPE_MISSING")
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
                "family": self.family, "symbol": self.symbol,
                "sessions": list(self.sessions),
                "event_states": list(self.event_states), "regimes": list(self.regimes),
                "evidence_bundle_id": self.evidence_bundle_id, "result": "PASS",
                "approval_artifact_id": self.approval_artifact_id,
                "evaluator_id": self.approval_evaluator_id,
                "approved_at": self.approved_at,
                "minimum_oos_samples": self.minimum_oos_samples,
            }
            if any(self.approval_artifact.get(key) != value
                   for key, value in expected.items()):
                raise ValueError("TOOL_APPROVAL_ARTIFACT_SCOPE_MISMATCH")
            if not str(self.approval_artifact.get("invention_id", "")).strip():
                raise ValueError("TOOL_APPROVAL_INVENTION_ID_MISSING")
            if not str(self.approval_artifact.get("preregistration_id", "")).strip():
                raise ValueError("TOOL_APPROVAL_PREREGISTRATION_MISSING")
            if not str(self.approval_artifact.get("baseline_id", "")).strip():
                raise ValueError("TOOL_APPROVAL_BASELINE_MISSING")
            if not str(self.approval_artifact.get("reviewer_id", "")).strip():
                raise ValueError("TOOL_APPROVAL_REVIEWER_MISSING")
            if not str(self.approval_artifact.get("implementation_artifact_id", "")).strip():
                raise ValueError("TOOL_IMPLEMENTATION_ARTIFACT_MISSING")
            implementation_hash = str(self.approval_artifact.get("implementation_sha256", ""))
            if len(implementation_hash) != 64 or any(
                char not in "0123456789abcdef" for char in implementation_hash.lower()
            ):
                raise ValueError("TOOL_IMPLEMENTATION_HASH_INVALID")

    def eligible_for(self, context: MarketContext) -> bool:
        self.validate()
        return (
            self.status == "APPROVED"
            and self.oos_samples >= self.minimum_oos_samples
            and self.family in FAMILIES
            and context.symbol == self.symbol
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
    session: str | None = None
    event_state: str | None = None
    regime: str | None = None

    def validate(self) -> None:
        if self.family not in FAMILIES:
            raise ValueError("FAMILY_POLICY_INVALID")
        if self.minimum_specialists < 1 or self.minimum_independent_sources < 1:
            raise ValueError("FAMILY_QUORUM_INVALID")
        if not 0 <= self.minimum_confidence <= 1 or not 0 <= self.minimum_quality <= 1:
            raise ValueError("FAMILY_THRESHOLD_INVALID")
        if self.session is not None and self.session not in SESSIONS:
            raise ValueError("FAMILY_POLICY_SESSION_INVALID")
        if self.event_state is not None and self.event_state not in EVENT_STATES:
            raise ValueError("FAMILY_POLICY_EVENT_STATE_INVALID")
        if self.regime is not None and not self.regime.strip():
            raise ValueError("FAMILY_POLICY_REGIME_INVALID")

    @property
    def scope_key(self) -> tuple[str | None, str | None, str | None]:
        return self.session, self.event_state, self.regime

    @property
    def specificity(self) -> int:
        return sum(value is not None for value in self.scope_key)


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
        self.policies: dict[str, list[FamilyPolicy]] = {f: [] for f in FAMILIES}
        for policy in supplied:
            policy.validate()
            self.policies[policy.family].append(policy)
        if any(not items for items in self.policies.values()):
            raise ValueError("ALL_FOUR_INDEPENDENT_FAMILY_POLICIES_REQUIRED")
        for family, items in self.policies.items():
            keys = [item.scope_key for item in items]
            if len(keys) != len(set(keys)):
                raise ValueError(f"DUPLICATE_FAMILY_POLICY_SCOPE:{family}")
            if (None, None, None) not in keys:
                raise ValueError(f"BASE_FAMILY_POLICY_REQUIRED:{family}")

    def _policy_for(self, family: str, context: MarketContext) -> FamilyPolicy:
        matches = [policy for policy in self.policies[family]
            if (policy.session is None or policy.session == context.session)
            and (policy.event_state is None or policy.event_state == context.event_state)
            and (policy.regime is None or policy.regime == context.regime)]
        if not matches:
            raise ValueError(f"NO_FAMILY_POLICY_FOR_CONTEXT:{family}")
        best_specificity = max(policy.specificity for policy in matches)
        best = [policy for policy in matches
                if policy.specificity == best_specificity]
        if len(best) != 1:
            raise ValueError(f"AMBIGUOUS_FAMILY_POLICY_FOR_CONTEXT:{family}")
        return best[0]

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
            policy = self._policy_for(family, context)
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
                "status": status, "policy_scope": policy.scope_key,
                "minimum_confidence": policy.minimum_confidence,
                "minimum_quality": policy.minimum_quality,
                "selected_tool_id": tool_selection.tool_id,
                "eligible_tool_ids": tool_selection.eligible_tool_ids,
                "tool_rejections": tool_selection.reason_codes,
                "fresh_specialist_count": len(fresh),
                "independent_source_count": len(sources),
                "evidence_count": len(evidence_ids),
                "reason_codes": family_results[family].reason_codes,
            }
        identity = "|".join((context.context_id, *(f"{k}:{v.status}:{v.direction}"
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



@dataclass(frozen=True)
class SpecialistEvidence:
    family: str
    specialist_id: str
    context_id: str
    evidence_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    observed_at: str
    features: Mapping[str, Any]

    def validate(self, context: MarketContext) -> int:
        if self.family not in FAMILIES:
            raise ValueError("SPECIALIST_EVIDENCE_FAMILY_INVALID")
        if self.specialist_id not in CentralDecisionEngineer.REQUIRED_SPECIALISTS:
            raise ValueError("SPECIALIST_EVIDENCE_AGENT_UNKNOWN")
        if self.context_id != context.context_id:
            raise ValueError("SPECIALIST_EVIDENCE_CONTEXT_MISMATCH")
        if not self.evidence_ids or not self.source_ids:
            raise ValueError("SPECIALIST_EVIDENCE_PROVENANCE_MISSING")
        if not isinstance(self.features, Mapping):
            raise ValueError("SPECIALIST_FEATURES_INVALID")
        observed = _aware(self.observed_at, "SPECIALIST_OBSERVED_AT")
        age = (_aware(context.as_of, "MARKET_AS_OF") - observed).total_seconds()
        if age < 0:
            raise ValueError("SPECIALIST_EVIDENCE_LOOKAHEAD")
        return ceil(age)


def _number(features: Mapping[str, Any], key: str, *, minimum: float | None = None,
            maximum: float | None = None) -> float:
    try:
        value = float(features[key])
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"SPECIALIST_FEATURE_MISSING_OR_INVALID:{key}") from exc
    if not isfinite(value):
        raise ValueError(f"SPECIALIST_FEATURE_NON_FINITE:{key}")
    if minimum is not None and value < minimum:
        raise ValueError(f"SPECIALIST_FEATURE_BELOW_MINIMUM:{key}")
    if maximum is not None and value > maximum:
        raise ValueError(f"SPECIALIST_FEATURE_ABOVE_MAXIMUM:{key}")
    return value


def _series(features: Mapping[str, Any], key: str, minimum_length: int = 3) -> list[float]:
    raw = features.get(key)
    if not isinstance(raw, (list, tuple)) or len(raw) < minimum_length:
        raise ValueError(f"SPECIALIST_SERIES_MISSING_OR_SHORT:{key}")
    values = [float(x) for x in raw]
    if not all(isfinite(x) for x in values):
        raise ValueError(f"SPECIALIST_SERIES_NON_FINITE:{key}")
    return values


class SpecialistAgentSuite:
    """Six deterministic evidence processors; learned AI models can later implement
    the same contract. No agent fetches data or invents missing observations.
    """

    def evaluate(self, context: MarketContext,
                 evidence: Sequence[SpecialistEvidence]) -> tuple[SpecialistAssessment, ...]:
        context.validate()
        agents = {
            "price_structure": self._price_structure,
            "volatility_liquidity": self._volatility_liquidity,
            "macro_indices": self._macro_indices,
            "news_events": self._news_events,
            "cross_asset": self._cross_asset,
            "session_calendar": self._session_calendar,
        }
        seen: set[tuple[str, str]] = set()
        assessments: list[SpecialistAssessment] = []
        for item in evidence:
            age = item.validate(context)
            key = (item.family, item.specialist_id)
            if key in seen:
                raise ValueError("DUPLICATE_SPECIALIST_EVIDENCE_SCOPE")
            seen.add(key)
            assessment = agents[item.specialist_id](context, item, age)
            assessment.validate()
            assessments.append(assessment)
        return tuple(assessments)

    @staticmethod
    def _result(item: SpecialistEvidence, age: int, direction: int,
                confidence: float, quality: float,
                limitations: tuple[str, ...] = (),
                facts: Mapping[str, Any] | None = None) -> SpecialistAssessment:
        return SpecialistAssessment(item.specialist_id, item.family, item.context_id,
            item.evidence_ids, item.source_ids, direction,
            max(0.0, min(1.0, confidence)), max(0.0, min(1.0, quality)),
            age, limitations, facts or {})

    def _price_structure(self, context: MarketContext, item: SpecialistEvidence,
                         age: int) -> SpecialistAssessment:
        closes = _series(item.features, "closes", 5)
        highs = _series(item.features, "highs", 5)
        lows = _series(item.features, "lows", 5)
        if not (len(closes) == len(highs) == len(lows)):
            raise ValueError("PRICE_OHLC_SERIES_LENGTH_MISMATCH")
        if any(c <= 0 or h < l or c > h or c < l
               for c, h, l in zip(closes, highs, lows)):
            raise ValueError("PRICE_OHLC_INVALID")
        changes = [log(closes[i] / closes[i-1]) * 10000
                   for i in range(1, len(closes))]
        path = sum(abs(x) for x in changes)
        net = log(closes[-1] / closes[0]) * 10000
        efficiency = abs(net) / path if path else 0.0
        mean_range = sum((h-l)/c*10000 for h, l, c in zip(highs, lows, closes)) / len(closes)
        confidence = min(1.0, abs(net) / max(mean_range * sqrt(len(closes)), 1.0))
        return self._result(item, age, 1 if net > 0 else -1 if net < 0 else 0,
            confidence, efficiency, facts={"net_move_bps": net,
            "path_efficiency": efficiency, "mean_range_bps": mean_range})

    def _volatility_liquidity(self, context: MarketContext, item: SpecialistEvidence,
                              age: int) -> SpecialistAssessment:
        atr = _number(item.features, "atr_bps", minimum=0.000001)
        spread = _number(item.features, "spread_bps", minimum=0)
        realized = _number(item.features, "realized_vol_bps", minimum=0.000001)
        liquidity = _number(item.features, "liquidity_score", minimum=0, maximum=1)
        volume_z = _number(item.features, "volume_zscore")
        spread_load = min(1.0, spread / atr)
        shock_load = min(1.0, abs(realized / atr - 1.0) / 3.0)
        quality = liquidity * (1.0 - spread_load) * (1.0 - 0.5 * shock_load)
        return self._result(item, age, 0, 0.0, quality,
            facts={"atr_bps": atr, "spread_to_atr": spread_load,
                   "realized_to_atr": realized/atr, "volume_zscore": volume_z})

    def _macro_indices(self, context: MarketContext, item: SpecialistEvidence,
                       age: int) -> SpecialistAssessment:
        strengths = item.features.get("currency_strength")
        if not isinstance(strengths, Mapping):
            raise ValueError("MACRO_CURRENCY_STRENGTH_MISSING")
        base, quote = context.symbol[:3].upper(), context.symbol[3:6].upper()
        base_strength = _number(strengths, base)
        quote_strength = _number(strengths, quote)
        rate_diff = _number(item.features, "rate_differential_bps")
        bias = base_strength - quote_strength + 0.1 * rate_diff
        dxy = item.features.get("dxy_return_bps")
        if dxy is not None:
            dxy_value = float(dxy)
            if not isfinite(dxy_value):
                raise ValueError("MACRO_DXY_NON_FINITE")
            if quote == "USD":
                bias -= 0.25 * dxy_value
            elif base == "USD":
                bias += 0.25 * dxy_value
        normalization = _number(item.features, "normalization_bps", minimum=0.000001)
        confidence = min(1.0, abs(bias) / normalization)
        return self._result(item, age, 1 if bias > 0 else -1 if bias < 0 else 0,
            confidence, min(1.0, (len(strengths) >= 2) * 0.7 + 0.3),
            facts={"macro_pair_bias_bps": bias, "base_strength": base_strength,
                   "quote_strength": quote_strength, "dxy_return_bps": dxy})

    def _news_events(self, context: MarketContext, item: SpecialistEvidence,
                     age: int) -> SpecialistAssessment:
        complete = item.features.get("calendar_complete")
        if complete is not True:
            raise ValueError("NEWS_CALENDAR_COMPLETENESS_UNCONFIRMED")
        if context.event_calendar_snapshot_id:
            if item.features.get("event_calendar_snapshot_id") != context.event_calendar_snapshot_id:
                raise ValueError("NEWS_EVENT_CALENDAR_SNAPSHOT_MISMATCH")
            source_ids = item.features.get("event_calendar_source_ids")
            if not isinstance(source_ids, (list, tuple)) or set(source_ids) != set(
                context.event_calendar_source_ids
            ):
                raise ValueError("NEWS_EVENT_CALENDAR_SOURCE_MISMATCH")
        surprises = item.features.get("surprise_z_by_currency", {})
        if not isinstance(surprises, Mapping):
            raise ValueError("NEWS_SURPRISE_MAP_INVALID")
        base, quote = context.symbol[:3].upper(), context.symbol[3:6].upper()
        fallback_surprises = {str(k).upper(): float(v) for k, v in surprises.items()}
        if not all(isfinite(v) for v in fallback_surprises.values()):
            raise ValueError("NEWS_SURPRISE_NON_FINITE")
        observed_surprises: dict[str, float] = {}
        impact_weights = {"HIGH": 1.0, "MEDIUM": 0.5, "LOW": 0.2}
        observed_impacts: list[str] = []
        unmapped_event_ids: list[str] = []
        scales = item.features.get("surprise_std_by_event_id", {})
        if not isinstance(scales, Mapping):
            raise ValueError("NEWS_SURPRISE_SCALE_MAP_INVALID")
        # A raw surprise has no universal bullish/bearish meaning. The event
        # taxonomy must explicitly state whether a positive surprise supports
        # or harms its currency (e.g. inflation and employment differ).
        raw_event_observations = [
            event for event in context.events
            if event.actual is not None and event.forecast is not None
            and (not context.event_relevant_currencies
                 or event.currency.upper() in context.event_relevant_currencies)
            and (not context.event_relevant_categories
                 or event.category in context.event_relevant_categories)
            and (not context.event_relevant_impacts
                 or event.impact in context.event_relevant_impacts)
        ]
        for event in raw_event_observations:
            if event.currency_effect_sign is None:
                unmapped_event_ids.append(event.event_id)
                continue
            scale = (float(event.surprise_std) if event.surprise_std is not None
                     else _number(scales, event.event_id, minimum=0.000001))
            z_score = (float(event.actual) - float(event.forecast)) / scale
            if not isfinite(z_score):
                raise ValueError("NEWS_COMPUTED_SURPRISE_NON_FINITE")
            currency = event.currency.upper()
            adjusted = z_score * event.currency_effect_sign
            observed_surprises[currency] = observed_surprises.get(currency, 0.0) + adjusted
            observed_impacts.append(event.impact)
        # Never fall back to a model/vendor aggregate when raw observations
        # exist but their economic direction has not been mapped.
        if raw_event_observations:
            currency_surprises = observed_surprises
            impact = (max(observed_impacts, key=lambda x: impact_weights[x])
                      if observed_impacts else "LOW")
        else:
            currency_surprises = fallback_surprises
            impact = str(item.features.get("event_impact", "LOW")).upper()
        base_z = currency_surprises.get(base, 0.0)
        quote_z = currency_surprises.get(quote, 0.0)
        if impact not in impact_weights:
            raise ValueError("NEWS_IMPACT_INVALID")
        weight = impact_weights[impact]
        uncertainty = _number(item.features, "release_uncertainty",
                              minimum=0, maximum=1)
        bias = (base_z - quote_z) * weight * (1.0 - uncertainty)
        confidence = min(1.0, abs(bias) / 3.0)
        mapping_quality = (1.0 if not unmapped_event_ids else
                           len(observed_impacts) / max(1, len(raw_event_observations)))
        quality = ((1.0 - uncertainty) *
                   (1.0 if context.event_state != "NORMAL" else 0.8) *
                   mapping_quality)
        limitations = (("UNMAPPED_EVENT_DIRECTION",) if unmapped_event_ids else ())
        return self._result(item, age, 1 if bias > 0 else -1 if bias < 0 else 0,
            confidence, quality, limitations, facts={"surprise_bias_z": bias,
            "event_impact": impact, "release_uncertainty": uncertainty,
            "raw_event_count": len(raw_event_observations),
            "directionally_mapped_event_count": len(observed_impacts),
            "unmapped_event_ids": tuple(unmapped_event_ids),
            "fallback_aggregate_used": not raw_event_observations})

    def _cross_asset(self, context: MarketContext, item: SpecialistEvidence,
                     age: int) -> SpecialistAssessment:
        related = item.features.get("related_returns_bps")
        if isinstance(related, Mapping):
            target = _series(item.features, "target_returns_bps", 5)
            relationships = item.features.get("relationship_signs")
            if not isinstance(relationships, Mapping) or len(related) < 2:
                raise ValueError("CROSS_ASSET_RELATIONSHIP_MAP_MISSING")
            scores: list[float] = []
            correlations: dict[str, float] = {}
            for instrument, raw_series in related.items():
                values = [float(x) for x in raw_series]
                if len(values) != len(target) or not all(isfinite(x) for x in values):
                    raise ValueError("CROSS_ASSET_SERIES_ALIGNMENT_INVALID")
                relation = float(relationships.get(instrument, 0))
                if relation not in (-1.0, 1.0):
                    raise ValueError("CROSS_ASSET_RELATIONSHIP_SIGN_INVALID")
                target_mean = sum(target) / len(target)
                related_mean = sum(values) / len(values)
                covariance = sum((x-target_mean)*(y-related_mean)
                                 for x, y in zip(target, values))
                target_var = sum((x-target_mean)**2 for x in target)
                related_var = sum((y-related_mean)**2 for y in values)
                corr = (covariance / sqrt(target_var*related_var)
                        if target_var > 0 and related_var > 0 else 0.0)
                correlations[str(instrument)] = corr
                expected_alignment = max(0.0, corr * relation)
                recent = sum(values[-3:]) / 3.0
                scale = sqrt(sum((x-related_mean)**2 for x in values) / len(values))
                momentum = recent / max(scale, 0.000001)
                score = max(-1.0, min(1.0, momentum / 3.0)) * relation * expected_alignment
                scores.append(score)
            mean_score = sum(scores) / len(scores)
            direction = 1 if mean_score > 0 else -1 if mean_score < 0 else 0
            agreement = (sum((v > 0) == (direction > 0) for v in scores if v != 0)
                         / max(1, sum(v != 0 for v in scores)))
            return self._result(item, age, direction, abs(mean_score), agreement,
                facts={"mean_confirmation": mean_score,
                       "independent_markets": len(scores), "agreement": agreement,
                       "correlations": correlations})
        confirmations = item.features.get("confirmation_scores")
        if not isinstance(confirmations, Mapping) or len(confirmations) < 2:
            raise ValueError("CROSS_ASSET_CONFIRMATIONS_INSUFFICIENT")
        values = [float(v) for v in confirmations.values()]
        if not all(isfinite(v) and -1 <= v <= 1 for v in values):
            raise ValueError("CROSS_ASSET_CONFIRMATION_OUT_OF_RANGE")
        mean_score = sum(values) / len(values)
        direction = 1 if mean_score > 0 else -1 if mean_score < 0 else 0
        agreement = (sum((v > 0) == (direction > 0) for v in values if v != 0)
                     / max(1, sum(v != 0 for v in values)))
        return self._result(item, age, direction, abs(mean_score), agreement,
            facts={"mean_confirmation": mean_score,
                   "independent_markets": len(values), "agreement": agreement})

    def _session_calendar(self, context: MarketContext, item: SpecialistEvidence,
                          age: int) -> SpecialistAssessment:
        if item.features.get("calendar_verified") is not True:
            raise ValueError("SESSION_CALENDAR_NOT_VERIFIED")
        if item.features.get("calendar_snapshot_id") != context.session_calendar_snapshot_id:
            raise ValueError("SESSION_CALENDAR_SNAPSHOT_MISMATCH")
        if item.features.get("session") != context.session:
            raise ValueError("SESSION_CALENDAR_LABEL_MISMATCH")
        source_ids = item.features.get("calendar_source_ids")
        if not isinstance(source_ids, (list, tuple)) or set(source_ids) != set(
            context.session_calendar_source_ids
        ):
            raise ValueError("SESSION_CALENDAR_SOURCE_MISMATCH")
        liquidity = _number(item.features, "session_liquidity_score",
                            minimum=0, maximum=1)
        alignment = _number(item.features, "candle_alignment_score",
                            minimum=0, maximum=1)
        minutes_since_open = _number(item.features, "minutes_since_session_open",
                                     minimum=0)
        minutes_to_close = _number(item.features, "minutes_to_session_close",
                                   minimum=0)
        # A session near its close or with poor candle alignment receives less weight.
        close_penalty = min(1.0, minutes_to_close / 30.0)
        quality = liquidity * alignment * close_penalty
        return self._result(item, age, 0, 0.0, quality,
            facts={"session": context.session, "minutes_since_open": minutes_since_open,
                   "minutes_to_close": minutes_to_close,
                   "calendar_snapshot_id": context.session_calendar_snapshot_id})



def bind_session_calendar_snapshot(context: MarketContext, snapshot: Any) -> MarketContext:
    """Bind the schedule-derived session label and provenance to a market context."""
    if _aware(context.as_of, "MARKET_AS_OF") != _aware(snapshot.as_of, "SESSION_AS_OF"):
        raise ValueError("SESSION_CALENDAR_AS_OF_MISMATCH")
    if not snapshot.verified or not snapshot.snapshot_id or not snapshot.source_ids:
        raise ValueError("SESSION_CALENDAR_SNAPSHOT_UNVERIFIED")
    bound = replace(context, session=snapshot.session,
        session_calendar_snapshot_id=snapshot.snapshot_id,
        session_calendar_source_ids=tuple(snapshot.source_ids))
    bound.validate()
    return bound


def run_market_intelligence_cycle(
    context: MarketContext,
    specialist_evidence: Sequence[SpecialistEvidence],
    tools: Sequence[ToolProfile],
    policies: Sequence[FamilyPolicy] | None = None,
) -> MarketDecision:
    """Run evidence processors and the single central arbiter for all four families."""
    context.validate()
    if not context.session_calendar_snapshot_id or not context.session_calendar_source_ids:
        raise ValueError("SESSION_CALENDAR_SNAPSHOT_REQUIRED_FOR_FULL_CYCLE")
    if not context.event_calendar_snapshot_id or not context.event_calendar_source_ids:
        raise ValueError("EVENT_CALENDAR_SNAPSHOT_REQUIRED_FOR_FULL_CYCLE")
    if not context.event_relevance_profile_id or not context.event_relevance_profile_version:
        raise ValueError("INSTRUMENT_EVENT_RELEVANCE_PROFILE_REQUIRED")
    assessments = SpecialistAgentSuite().evaluate(context, specialist_evidence)
    return CentralDecisionEngineer(policies).decide(context, assessments, tools)



class SQLiteToolRegistry:
    """Versioned append-only registry for session/event/regime-specific tool IDs."""

    def __init__(self, database_path: str = ":memory:"):
        self._db = sqlite3.connect(database_path)
        self._db.row_factory = sqlite3.Row
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS adaptive_tool_registry (
                tool_id TEXT NOT NULL,
                version TEXT NOT NULL,
                registered_at TEXT NOT NULL,
                profile_json TEXT NOT NULL,
                profile_sha256 TEXT NOT NULL,
                PRIMARY KEY (tool_id, version)
            )
        """)
        self._db.executescript("""
            CREATE TRIGGER IF NOT EXISTS adaptive_tool_registry_no_update
            BEFORE UPDATE ON adaptive_tool_registry
            BEGIN SELECT RAISE(ABORT, 'ADAPTIVE_TOOL_REGISTRY_APPEND_ONLY'); END;
            CREATE TRIGGER IF NOT EXISTS adaptive_tool_registry_no_delete
            BEFORE DELETE ON adaptive_tool_registry
            BEGIN SELECT RAISE(ABORT, 'ADAPTIVE_TOOL_REGISTRY_APPEND_ONLY'); END;
        """)
        self._db.commit()

    def register(self, profile: ToolProfile, registered_at: str) -> str:
        profile.validate()
        timestamp = _aware(registered_at, "TOOL_REGISTRATION_TIME").isoformat()
        payload = asdict(profile)
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                               allow_nan=False)
        digest = sha256(canonical.encode("utf-8")).hexdigest()
        try:
            self._db.execute("""
                INSERT INTO adaptive_tool_registry
                (tool_id, version, registered_at, profile_json, profile_sha256)
                VALUES (?, ?, ?, ?, ?)
            """, (profile.tool_id, profile.version, timestamp, canonical, digest))
            self._db.commit()
        except sqlite3.IntegrityError as exc:
            self._db.rollback()
            raise ValueError("TOOL_ID_VERSION_ALREADY_REGISTERED") from exc
        return digest

    def profiles(self) -> tuple[ToolProfile, ...]:
        rows = self._db.execute("""
            SELECT profile_json, profile_sha256
            FROM adaptive_tool_registry ORDER BY tool_id, version
        """).fetchall()
        result: list[ToolProfile] = []
        for row in rows:
            payload = row["profile_json"]
            if sha256(payload.encode("utf-8")).hexdigest() != row["profile_sha256"]:
                raise ValueError("TOOL_REGISTRY_PROFILE_HASH_MISMATCH")
            data = json.loads(payload)
            for key in ("sessions", "event_states", "regimes", "known_limitations"):
                data[key] = tuple(data.get(key, ()))
            result.append(ToolProfile(**data))
            result[-1].validate()
        return tuple(result)

    def profiles_for_context(self, context: MarketContext) -> tuple[ToolProfile, ...]:
        context.validate()
        return tuple(profile for profile in self.profiles()
                     if profile.eligible_for(context))

    def close(self) -> None:
        self._db.close()



def run_adaptive_invention_pipeline(
    decision: MarketDecision,
    components: Sequence[Any],
    preregistrations: Mapping[str, Mapping[str, str]],
    registry: Any,
    evaluation_evidence_by_invention: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Turn scoped tool gaps into persisted inventions and independent evaluations.

    Every gap requires an explicitly supplied baseline and preregistration. The
    bridge never invents preregistration IDs, auto-approves tools, or promotes
    candidates. The existing invention orchestrator persists each scoped cycle.
    """
    from .invention_cycle import ResearchContext
    from .invention_orchestrator import run_persisted_invention_cycle

    if not decision.research_only or decision.signal_delivery_enabled or decision.order_execution_enabled:
        raise ValueError("ADAPTIVE_INVENTION_PIPELINE_RESEARCH_ONLY_REQUIRED")
    results: list[dict[str, Any]] = []
    supplied_evaluations = evaluation_evidence_by_invention or {}
    for request in decision.invention_requests:
        preregistration = preregistrations.get(request.request_id)
        if not isinstance(preregistration, Mapping):
            results.append({"request_id": request.request_id,
                "status": "AWAITING_PREREGISTRATION", "persisted": False,
                "reason_codes": ["PREREGISTRATION_REQUIRED"]})
            continue
        baseline_id = str(preregistration.get("baseline_id", "")).strip()
        preregistration_id = str(preregistration.get("preregistration_id", "")).strip()
        if not baseline_id or not preregistration_id:
            results.append({"request_id": request.request_id,
                "status": "AWAITING_PREREGISTRATION", "persisted": False,
                "reason_codes": ["BASELINE_AND_PREREGISTRATION_REQUIRED"]})
            continue
        research_context = ResearchContext(
            family=request.family, symbol=decision.symbol, session=request.session,
            regime=request.regime, snapshot_id=decision.decision_id,
            event_state=request.event_state)
        gap_evidence = invention_request_to_gap_evidence(request)
        report = run_persisted_invention_cycle(
            registry, research_context, gap_evidence, components,
            baseline_id, preregistration_id, supplied_evaluations)
        results.append({
            "request_id": request.request_id,
            "status": report["status"],
            "persisted": report["cycle_persisted"],
            "cycle_id": report["cycle"]["cycle_id"],
            "event_state": request.event_state,
            "family": request.family,
            "session": request.session,
            "regime": request.regime,
            "candidate_inventions_count": report["cycle"]["candidate_inventions_count"],
            "evaluation_persistence": report["evaluation_persistence"],
            "registry_counts": report["registry_counts"],
            "production_promotion_enabled": False,
            "signal_delivery_enabled": False,
            "trade_execution_enabled": False,
        })
    return {
        "decision_id": decision.decision_id,
        "requests_processed": len(results),
        "results": results,
        "research_only": True,
        "production_promotion_enabled": False,
        "signal_delivery_enabled": False,
        "trade_execution_enabled": False,
    }



def build_approved_tool_profile(invention: Any, evaluation_result: Any,
                                approval_artifact: Mapping[str, Any]) -> ToolProfile:
    """Create an APPROVED scoped tool only after validation candidate + separate review.

    The approval artifact must identify the implemented code, evaluator, reviewer,
    baseline, preregistration, exact instrument/family/session/event/regime scope,
    and minimum OOS sample. This function never treats composition alone as approval.
    """
    from .invention_cycle import InventionStatus

    if evaluation_result.invention_id != invention.invention_id:
        raise ValueError("TOOL_EVALUATION_INVENTION_ID_MISMATCH")
    if evaluation_result.status != InventionStatus.VALIDATION_CANDIDATE:
        raise ValueError("TOOL_REQUIRES_VALIDATION_CANDIDATE")
    if not evaluation_result.research_only or evaluation_result.production_promotion:
        raise ValueError("TOOL_EVALUATION_RESEARCH_ONLY_REQUIRED")
    if evaluation_result.reason_codes or not evaluation_result.gates or not all(
        value is True for value in evaluation_result.gates.values()
    ):
        raise ValueError("TOOL_EVALUATION_GATES_NOT_ALL_PASSED")
    if not isinstance(approval_artifact, Mapping):
        raise ValueError("TOOL_APPROVAL_ARTIFACT_INVALID")
    artifact = dict(approval_artifact)
    required = (
        "tool_id", "version", "approval_artifact_id", "evaluator_id", "reviewer_id",
        "approved_at", "minimum_oos_samples", "evidence_bundle_id", "implementation_artifact_id",
        "implementation_sha256", "result", "invention_id", "preregistration_id",
        "baseline_id", "family", "symbol", "session", "event_state", "regime",
    )
    missing = [key for key in required if key not in artifact or artifact[key] in ("", None)]
    if missing:
        raise ValueError(f"TOOL_APPROVAL_FIELDS_MISSING:{','.join(missing)}")
    expected = {
        "invention_id": invention.invention_id,
        "preregistration_id": invention.preregistration_id,
        "baseline_id": invention.baseline_id,
        "family": invention.context.family,
        "symbol": invention.context.symbol,
        "session": invention.context.session,
        "event_state": invention.context.event_state,
        "regime": invention.context.regime,
        "result": "PASS",
    }
    if any(artifact.get(key) != value for key, value in expected.items()):
        raise ValueError("TOOL_APPROVAL_SCOPE_MISMATCH")
    minimum_samples = int(artifact["minimum_oos_samples"])
    if minimum_samples < 1 or evaluation_result.sample_size < minimum_samples:
        raise ValueError("TOOL_APPROVAL_OOS_SAMPLE_BELOW_MINIMUM")
    approved_at = str(artifact["approved_at"])
    _aware(approved_at, "TOOL_APPROVED_AT")
    metrics = evaluation_result.metrics
    for key in ("net_expectancy_bps", "profit_factor", "win_rate"):
        if key not in metrics or not isfinite(float(metrics[key])):
            raise ValueError(f"TOOL_APPROVAL_METRIC_MISSING_OR_INVALID:{key}")
    canonical = json.dumps(artifact, sort_keys=True, separators=(",", ":"), allow_nan=False)
    profile = ToolProfile(
        tool_id=str(artifact["tool_id"]), version=str(artifact["version"]),
        family=invention.context.family, symbol=invention.context.symbol,
        sessions=(invention.context.session,), event_states=(invention.context.event_state,),
        regimes=(invention.context.regime,), status="APPROVED",
        minimum_oos_samples=minimum_samples, oos_samples=evaluation_result.sample_size,
        net_expectancy_bps=float(metrics["net_expectancy_bps"]),
        win_rate=float(metrics["win_rate"]), profit_factor=float(metrics["profit_factor"]),
        evidence_bundle_id=str(artifact["evidence_bundle_id"]),
        known_limitations=tuple(sorted({limitation for component in invention.components
                                        for limitation in component.known_limitations})),
        approval_artifact_id=str(artifact["approval_artifact_id"]),
        approval_artifact_sha256=sha256(canonical.encode("utf-8")).hexdigest(),
        approval_evaluator_id=str(artifact["evaluator_id"]),
        approved_at=approved_at, approval_artifact=artifact,
    )
    profile.validate()
    return profile



def register_reviewed_tool(invention: Any, evaluation_result: Any,
                           approval_artifact: Mapping[str, Any],
                           registry: SQLiteToolRegistry,
                           registered_at: str) -> dict[str, Any]:
    """Build and append an approved tool profile after external reviewer attestation."""
    profile = build_approved_tool_profile(invention, evaluation_result, approval_artifact)
    profile_digest = registry.register(profile, registered_at)
    return {
        "tool_id": profile.tool_id,
        "version": profile.version,
        "profile_sha256": profile_digest,
        "approval_artifact_sha256": profile.approval_artifact_sha256,
        "status": profile.status,
        "symbol": profile.symbol,
        "family": profile.family,
        "sessions": profile.sessions,
        "event_states": profile.event_states,
        "regimes": profile.regimes,
        "production_promotion": False,
        "signal_delivery_enabled": False,
        "trade_execution_enabled": False,
    }
