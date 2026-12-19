import hashlib
import json

from app.research.adaptive_market_intelligence import (
    AdaptiveSelfAuditor, CandleWindow, CentralDecisionEngineer, ClosedToolOutcome,
    EconomicEvent, FamilyPolicy, MarketContext, SpecialistAssessment, ToolProfile,
    SQLiteToolOutcomeMemory,
    required_specialist_contracts,
)


def context(session="LONDON", event_state="NORMAL"):
    return MarketContext(
        as_of="2026-12-19T08:00:00Z", symbol="EURUSD", session=session,
        regime="TRENDING", event_state=event_state,
        candles=(CandleWindow("M5", "2026-12-19T07:55:00Z",
                              "2026-12-19T08:05:00Z", "exchange-calendar-v1"),),
        events=(), macro_snapshot_id="macro-1",
        cross_asset_snapshot_id="cross-1", liquidity_snapshot_id="liq-1",
    )


def specialists(ctx=None):
    ctx = ctx or context()
    roles = required_specialist_contracts()
    return [SpecialistAssessment(role, family, ctx.context_id,
            (f"evidence-{family}-{i}",), (f"source-{family}-{i}",),
            1, .82, .80, 60)
            for family in ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")
            for i, role in enumerate(roles)]


def tool(**overrides):
    values = dict(tool_id="tool-europe-trend", version="1.0", family="SCALP",
        sessions=("LONDON",), event_states=("NORMAL",), regimes=("TRENDING",),
        status="APPROVED", minimum_oos_samples=100, oos_samples=500,
        net_expectancy_bps=4.0, win_rate=.61, profit_factor=1.35,
        evidence_bundle_id="oos-bundle-1",
        approval_artifact_id="approval-tool-europe-1",
        approval_artifact_sha256="a" * 64,
        approval_evaluator_id="independent-evaluator-1",
        approved_at="2026-12-01T00:00:00Z")
    values.update(overrides)
    artifact = values.get("approval_artifact") or {
        "tool_id": values["tool_id"], "version": values["version"],
        "family": values["family"], "sessions": list(values["sessions"]),
        "event_states": list(values["event_states"]), "regimes": list(values["regimes"]),
        "evidence_bundle_id": values["evidence_bundle_id"], "result": "PASS",
    }
    values["approval_artifact"] = artifact
    if "approval_artifact_sha256" not in overrides:
        values["approval_artifact_sha256"] = hashlib.sha256(json.dumps(
            artifact, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()).hexdigest()
    return ToolProfile(**values)


def test_decision_engine_keeps_four_families_independent_and_shadow_only():
    result = CentralDecisionEngineer().decide(context(), specialists(), [tool()])
    assert set(result.family_decisions) == {
        "SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT"}
    assert result.family_decisions["SCALP"].selected_tool_id == "tool-europe-trend"
    assert result.family_decisions["SWING"].selected_tool_id is None
    assert result.signal_delivery_enabled is False
    assert result.order_execution_enabled is False
    assert result.family_decisions["SCALP"].status == "RESEARCH_CANDIDATE"


def test_tool_is_not_selected_outside_its_session_or_event_scope():
    ctx = context(session="NEW_YORK", event_state="RELEASE")
    result = CentralDecisionEngineer().decide(ctx, specialists(ctx), [tool()])
    assert result.family_decisions["SCALP"].selected_tool_id is None
    assert "NO_APPROVED_TOOL_FOR_SESSION_EVENT_REGIME" in (
        result.family_decisions["SCALP"].reason_codes)


def test_unapproved_or_under_sampled_tool_never_selected():
    result = CentralDecisionEngineer().decide(context(), specialists(), [
        tool(status="SHADOW_VALIDATED"),
        tool(tool_id="small", oos_samples=12)])
    assert result.family_decisions["SCALP"].selected_tool_id is None


def test_missing_macro_cross_asset_or_liquidity_blocks_candidate():
    ctx = context()
    ctx = MarketContext(ctx.as_of, ctx.symbol, ctx.session, ctx.regime, ctx.event_state,
        ctx.candles, ctx.events, "", "", "")
    result = CentralDecisionEngineer().decide(ctx, specialists(ctx), [tool()])
    assert result.family_decisions["SCALP"].status == "WATCHLIST"
    assert "MACRO_INDICES_SNAPSHOT_MISSING" in result.family_decisions["SCALP"].reason_codes


def test_invalid_or_future_candle_calendar_fails_closed():
    ctx = MarketContext("2026-12-19T08:00:00Z", "EURUSD", "LONDON", "TRENDING",
        "NORMAL", (CandleWindow("M5", "2026-12-19T08:05:00Z",
        "2026-12-19T08:10:00Z", "calendar"),))
    try:
        CentralDecisionEngineer().decide(ctx, specialists(), [tool()])
    except ValueError as exc:
        assert "CANDLE_START_IN_FUTURE" in str(exc)
    else:
        raise AssertionError("future candle must fail closed")


def test_economic_event_requires_explicit_source_and_observation_time():
    event = EconomicEvent("evt-1", "CPI", "USD", "HIGH",
        "2026-12-19T08:30:00Z", "calendar-source", "2026-12-19T07:00:00Z")
    ctx = context()
    ctx = MarketContext(ctx.as_of, ctx.symbol, ctx.session, "TRENDING", "PRE_EVENT",
        ctx.candles, (event,), "macro", "cross", "liq")
    ctx.validate()


def test_self_audit_separates_family_session_event_and_regime():
    outcomes = [
        ClosedToolOutcome("tool-a", "SCALP", "LONDON", "RELEASE", "VOLATILE",
                          "2026-12-19T09:00:00Z", 8.0, "o1"),
        ClosedToolOutcome("tool-a", "SCALP", "LONDON", "RELEASE", "VOLATILE",
                          "2026-12-19T09:05:00Z", -4.0, "o2"),
        ClosedToolOutcome("tool-a", "SCALP", "NEW_YORK", "NORMAL", "TRENDING",
                          "2026-12-19T14:00:00Z", 2.0, "o3"),
    ]
    report = AdaptiveSelfAuditor().audit(outcomes)
    assert report["group_count"] == 2
    assert report["scope_isolation"] is True
    assert {g["session"] for g in report["groups"]} == {"LONDON", "NEW_YORK"}
    assert report["groups"][0]["n"] == 2


def test_duplicate_outcome_evidence_is_rejected():
    outcome = ClosedToolOutcome("tool-a", "SCALP", "LONDON", "NORMAL", "TRENDING",
        "2026-12-19T09:00:00Z", 1.0, "same")
    try:
        AdaptiveSelfAuditor().audit([outcome, outcome])
    except ValueError as exc:
        assert "DUPLICATE_TOOL_OUTCOME_EVIDENCE" in str(exc)
    else:
        raise AssertionError("duplicate outcome evidence must fail")



def test_specialist_evidence_cannot_be_reused_across_families():
    all_agents = specialists()
    scalp_only = [agent for agent in all_agents if agent.family == "SCALP"]
    result = CentralDecisionEngineer().decide(context(), scalp_only, [tool()])
    assert result.family_decisions["SCALP"].status == "RESEARCH_CANDIDATE"
    assert result.family_decisions["SWING"].status == "BLOCKED"
    assert "REQUIRED_SPECIALIST_MISSING" in result.family_decisions["SWING"].reason_codes
    assert result.audit["family_isolation"] is True



def test_specialist_assessment_from_another_market_snapshot_is_rejected():
    other_context = context(session="NEW_YORK")
    try:
        CentralDecisionEngineer().decide(context(), specialists(other_context), [tool()])
    except ValueError as exc:
        assert "SPECIALIST_CONTEXT_MISMATCH" in str(exc)
    else:
        raise AssertionError("cross-context specialist evidence must be rejected")


def test_approved_tool_requires_evaluator_artifact_and_timestamp():
    invalid = tool(approval_artifact_sha256="", approval_evaluator_id="")
    result = CentralDecisionEngineer().decide(context(), specialists(), [invalid])
    assert result.family_decisions["SCALP"].selected_tool_id is None



def test_approval_artifact_hash_and_scope_are_recomputed():
    invalid_scope = tool(approval_artifact={"tool_id": "forged", "result": "PASS"})
    result = CentralDecisionEngineer().decide(context(), specialists(), [invalid_scope])
    assert result.family_decisions["SCALP"].selected_tool_id is None
    assert any("TOOL_APPROVAL_ARTIFACT_SCOPE_MISMATCH" in reason
               for reason in result.audit["SCALP"]["tool_rejections"])
    invalid_hash = tool(approval_artifact_sha256="b" * 64)
    result = CentralDecisionEngineer().decide(context(), specialists(), [invalid_hash])
    assert any("TOOL_APPROVAL_ARTIFACT_HASH_MISMATCH" in reason
               for reason in result.audit["SCALP"]["tool_rejections"])



def test_invention_request_is_adapted_to_existing_invention_cycle_contract():
    from app.research.adaptive_market_intelligence import (
        invention_request_to_gap_evidence,
    )
    result = CentralDecisionEngineer().decide(context(), specialists(), [])
    request = next(item for item in result.invention_requests if item.family == "SCALP")
    evidence = invention_request_to_gap_evidence(request)
    gap = evidence["unresolved_scientific_gaps"][0]
    assert evidence["evidence_ids"] == list(request.evidence_ids)
    assert evidence["provenance"]["family"] == "SCALP"
    assert request.request_id in gap["description"]
    assert gap["requested_capabilities"] == ["session_event_regime_specialist_tool"]



def test_tool_profile_must_have_one_atomic_session_event_and_regime():
    invalid = tool(sessions=("LONDON", "NEW_YORK"))
    result = CentralDecisionEngineer().decide(context(), specialists(), [invalid])
    assert result.family_decisions["SCALP"].selected_tool_id is None
    assert any("TOOL_SESSION_SCOPE_MUST_BE_ATOMIC" in reason
               for reason in result.audit["SCALP"]["tool_rejections"])


def test_persistent_tool_memory_recalculates_metrics_in_exact_scope_only():
    memory = SQLiteToolOutcomeMemory()
    profile = tool()
    memory.append(ClosedToolOutcome("tool-europe-trend", "SCALP", "LONDON",
        "NORMAL", "TRENDING", "2026-12-19T09:00:00Z", 5.0, "london-1"))
    memory.append(ClosedToolOutcome("tool-europe-trend", "SCALP", "NEW_YORK",
        "RELEASE", "VOLATILE", "2026-12-19T14:00:00Z", -9.0, "newyork-1"))
    summary = memory.refresh_profile_metrics(profile)
    assert summary["sample_size"] == 1
    assert summary["net_expectancy_bps"] == 5.0
    assert summary["scope"]["session"] == "LONDON"
    assert summary["evaluation_state"] == "NEEDS_MORE_DATA"
    assert summary["promotion_allowed"] is False
    assert memory.audit()["group_count"] == 2
    memory.close()


def test_persistent_tool_memory_rejects_duplicate_and_mutation():
    import sqlite3
    memory = SQLiteToolOutcomeMemory()
    outcome = ClosedToolOutcome("tool-a", "SCALP", "LONDON", "NORMAL", "TRENDING",
        "2026-12-19T09:00:00Z", 1.0, "same")
    memory.append(outcome)
    try:
        memory.append(outcome)
    except ValueError as exc:
        assert "DUPLICATE_TOOL_OUTCOME_EVIDENCE" in str(exc)
    else:
        raise AssertionError("duplicate must fail")
    try:
        memory._db.execute("UPDATE adaptive_tool_outcomes SET net_return_bps=99")
    except sqlite3.IntegrityError as exc:
        assert "ADAPTIVE_OUTCOME_MEMORY_APPEND_ONLY" in str(exc)
    else:
        raise AssertionError("outcome memory must be immutable")
    memory.close()
