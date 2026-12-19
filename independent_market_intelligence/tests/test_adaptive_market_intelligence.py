import hashlib
import json

from app.research.adaptive_market_intelligence import (
    AdaptiveSelfAuditor, CandleWindow, CentralDecisionEngineer, ClosedToolOutcome,
    EconomicEvent, FamilyPolicy, MarketContext, SpecialistAssessment, ToolProfile,
    SQLiteToolOutcomeMemory, SQLiteToolRegistry,
    required_specialist_contracts, run_market_intelligence_cycle,
    bind_session_calendar_snapshot, classify_event_state, bind_event_state_snapshot,
    InstrumentEventRelevanceProfile, classify_event_state_for_instrument,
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


def approved_event_profile(symbol, asset_class, currencies, impacts,
                           source_id, version, categories=()):
    base = InstrumentEventRelevanceProfile(
        symbol, asset_class, tuple(currencies), tuple(impacts),
        source_id, version, tuple(categories))
    artifact = {
        "profile_id": base.profile_id, "symbol": symbol,
        "asset_class": asset_class, "relevant_currencies": list(currencies),
        "impact_levels": list(impacts), "event_categories": list(categories),
        "source_id": source_id, "version": version,
        "approval_artifact_id": f"approval-{symbol}-{version}",
        "reviewer_id": "independent-domain-reviewer",
        "evaluator_id": "separate-event-study-evaluator",
        "evaluation_id": f"event-study-{symbol}-{version}",
        "evidence_bundle_id": f"event-study-bundle-{symbol}-{version}",
        "preregistration_id": f"event-prereg-{symbol}-{version}",
        "baseline_id": f"event-baseline-{symbol}-{version}",
        "oos_sample_size": 240, "minimum_oos_samples": 200,
        "approved_at": "2026-12-01T00:00:00Z", "result": "PASS",
    }
    digest = hashlib.sha256(json.dumps(
        artifact, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()).hexdigest()
    return InstrumentEventRelevanceProfile(
        symbol, asset_class, tuple(currencies), tuple(impacts),
        source_id, version, tuple(categories),
        artifact["approval_artifact_id"], digest,
        artifact["reviewer_id"], artifact["approved_at"], artifact)


def bind_calendar_for_test(ctx):
    from app.research.market_calendar import DSTSafeSessionCalendar, SessionSchedule
    schedule = SessionSchedule("LONDON", "Europe/London", tuple(range(7)),
        "00:00", "23:59", "test-session-calendar", "test-v1")
    snapshot = DSTSafeSessionCalendar().classify(ctx.as_of, [schedule])
    return bind_session_calendar_snapshot(ctx, snapshot), snapshot


def bind_event_calendar_for_test(ctx):
    profile = approved_event_profile(ctx.symbol, "FX", ("EUR", "USD", "GBP", "JPY"),
        ("HIGH",), "test-event-relevance-map", "v1")
    snapshot = classify_event_state_for_instrument(
        ctx.as_of, ctx.events, ("test-economic-calendar",), profile)
    return bind_event_state_snapshot(ctx, snapshot), snapshot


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
        evidence_bundle_id="oos-bundle-1", symbol="EURUSD",
        approval_artifact_id="approval-tool-europe-1",
        approval_artifact_sha256="a" * 64,
        approval_evaluator_id="independent-evaluator-1",
        approved_at="2026-12-01T00:00:00Z")
    values.update(overrides)
    artifact = values.get("approval_artifact") or {
        "tool_id": values["tool_id"], "version": values["version"],
        "family": values["family"], "symbol": values["symbol"],
        "sessions": list(values["sessions"]),
        "event_states": list(values["event_states"]), "regimes": list(values["regimes"]),
        "evidence_bundle_id": values["evidence_bundle_id"], "result": "PASS",
        "approval_artifact_id": values["approval_artifact_id"],
        "evaluator_id": values["approval_evaluator_id"],
        "approved_at": values["approved_at"],
        "minimum_oos_samples": values["minimum_oos_samples"],
        "invention_id": "fixture-invention",
        "preregistration_id": "fixture-preregistration",
        "baseline_id": "fixture-baseline",
        "reviewer_id": "fixture-reviewer",
        "implementation_artifact_id": "fixture-implementation",
        "implementation_sha256": "b" * 64,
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



def specialist_evidence(ctx, family, role, features, suffix="1"):
    from app.research.adaptive_market_intelligence import SpecialistEvidence
    return SpecialistEvidence(family, role, ctx.context_id,
        (f"ev-{family}-{role}-{suffix}",), (f"src-{family}-{role}-{suffix}",),
        ctx.as_of, features)


def test_specialist_agent_suite_derives_six_family_scoped_assessments():
    from app.research.adaptive_market_intelligence import SpecialistAgentSuite
    ctx, calendar_snapshot = bind_calendar_for_test(context())
    common = {
        "price_structure": {"closes": [1.1000, 1.1002, 1.1004, 1.1005, 1.1008],
            "highs": [1.1001, 1.1003, 1.1005, 1.1006, 1.1009],
            "lows": [1.0999, 1.1001, 1.1003, 1.1004, 1.1007]},
        "volatility_liquidity": {"atr_bps": 12, "spread_bps": 1,
            "realized_vol_bps": 10, "liquidity_score": .9, "volume_zscore": .4},
        "macro_indices": {"currency_strength": {"EUR": 10, "USD": -10},
            "rate_differential_bps": 100, "dxy_return_bps": -10,
            "normalization_bps": 10},
        "news_events": {"calendar_complete": True,
            "surprise_z_by_currency": {"EUR": 2.0, "USD": -2.0},
            "event_impact": "HIGH", "release_uncertainty": .1},
        "cross_asset": {"confirmation_scores": {"DXY": .9, "EURGBP": .8, "GBPUSD": .9}},
        "session_calendar": {"calendar_verified": True,
            "session_liquidity_score": .9, "candle_alignment_score": .95,
            "minutes_since_session_open": 60, "minutes_to_session_close": 120,
            "calendar_snapshot_id": calendar_snapshot.snapshot_id,
            "calendar_source_ids": list(calendar_snapshot.source_ids),
            "session": ctx.session},
    }
    evidence = [specialist_evidence(ctx, "SCALP", role, features)
                for role, features in common.items()]
    result = SpecialistAgentSuite().evaluate(ctx, evidence)
    assert len(result) == 6
    by_role = {item.specialist_id: item for item in result}
    assert by_role["price_structure"].direction == 1
    assert by_role["macro_indices"].direction == 1
    assert by_role["news_events"].direction == 1
    assert by_role["volatility_liquidity"].direction == 0
    assert all(item.family == "SCALP" for item in result)
    assert all(item.context_id == ctx.context_id for item in result)


def test_specialist_agent_rejects_future_observation_and_missing_raw_features():
    from app.research.adaptive_market_intelligence import (
        SpecialistAgentSuite, SpecialistEvidence,
    )
    ctx = context()
    future = SpecialistEvidence("SCALP", "price_structure", ctx.context_id,
        ("ev",), ("src",), "2026-12-19T08:01:00Z", {})
    try:
        SpecialistAgentSuite().evaluate(ctx, [future])
    except ValueError as exc:
        assert "SPECIALIST_EVIDENCE_LOOKAHEAD" in str(exc)
    else:
        raise AssertionError("future specialist evidence must fail")
    missing = SpecialistEvidence("SCALP", "price_structure", ctx.context_id,
        ("ev",), ("src",), ctx.as_of, {})
    try:
        SpecialistAgentSuite().evaluate(ctx, [missing])
    except ValueError as exc:
        assert "SPECIALIST_SERIES_MISSING_OR_SHORT:closes" in str(exc)
    else:
        raise AssertionError("missing raw price series must fail")


def test_specialist_agent_suite_rejects_duplicate_role_within_family():
    from app.research.adaptive_market_intelligence import (
        SpecialistAgentSuite, SpecialistEvidence,
    )
    ctx, calendar_snapshot = bind_calendar_for_test(context())
    one = SpecialistEvidence("SCALP", "session_calendar", ctx.context_id,
        ("ev1",), ("src1",), ctx.as_of, {
            "calendar_verified": True, "session_liquidity_score": .9,
            "candle_alignment_score": .9, "minutes_since_session_open": 10,
            "minutes_to_session_close": 120,
            "calendar_snapshot_id": calendar_snapshot.snapshot_id,
            "calendar_source_ids": list(calendar_snapshot.source_ids),
            "session": ctx.session})
    try:
        SpecialistAgentSuite().evaluate(ctx, [one, one])
    except ValueError as exc:
        assert "DUPLICATE_SPECIALIST_EVIDENCE_SCOPE" in str(exc)
    else:
        raise AssertionError("duplicate agent evidence must fail")



def test_full_market_cycle_runs_six_specialists_for_each_of_four_families():
    ctx = context()
    features = {
        "price_structure": {"closes": [1.1000, 1.1002, 1.1004, 1.1005, 1.1008],
            "highs": [1.1001, 1.1003, 1.1005, 1.1006, 1.1009],
            "lows": [1.0999, 1.1001, 1.1003, 1.1004, 1.1007]},
        "volatility_liquidity": {"atr_bps": 12, "spread_bps": 1,
            "realized_vol_bps": 10, "liquidity_score": .9, "volume_zscore": .4},
        "macro_indices": {"currency_strength": {"EUR": 10, "USD": -10},
            "rate_differential_bps": 100, "dxy_return_bps": -10,
            "normalization_bps": 10},
        "news_events": {"calendar_complete": True,
            "surprise_z_by_currency": {"EUR": 2.0, "USD": -2.0},
            "event_impact": "HIGH", "release_uncertainty": .1},
        "cross_asset": {"confirmation_scores": {"DXY": .9, "EURGBP": .8, "GBPUSD": .9}},
        "session_calendar": {"calendar_verified": True,
            "session_liquidity_score": .9, "candle_alignment_score": .95,
            "minutes_since_session_open": 60, "minutes_to_session_close": 120},
    }
    from app.research.market_calendar import DSTSafeSessionCalendar, SessionSchedule
    schedule = SessionSchedule("LONDON", "Europe/London", (0,1,2,3,4),
        "08:00", "17:00", "calendar-feed", "v1")
    ctx = MarketContext("2026-12-21T08:30:00Z", "EURUSD", "OFF_HOURS",
        "TRENDING", "NORMAL",
        (CandleWindow("M5", "2026-12-21T08:25:00Z",
                      "2026-12-21T08:35:00Z", "exchange-calendar-v1"),),
        (), "macro-1", "cross-1", "liq-1")
    snapshot = DSTSafeSessionCalendar().classify(ctx.as_of, [schedule])
    ctx = bind_session_calendar_snapshot(ctx, snapshot)
    ctx, event_snapshot = bind_event_calendar_for_test(ctx)
    features["news_events"].update({
        "event_calendar_snapshot_id": event_snapshot.snapshot_id,
        "event_calendar_source_ids": list(event_snapshot.source_ids),
    })
    features["session_calendar"].update({
        "calendar_snapshot_id": snapshot.snapshot_id,
        "calendar_source_ids": list(snapshot.source_ids),
        "session": snapshot.session,
    })
    evidence = [specialist_evidence(ctx, family, role, features[role], family)
                for family in ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")
                for role in required_specialist_contracts()]
    tools = [tool(family=family, tool_id=f"approved-{family}") for family in
             ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")]
    result = run_market_intelligence_cycle(ctx, evidence, tools)
    assert all(item.status == "RESEARCH_CANDIDATE"
               for item in result.family_decisions.values())
    assert len(result.family_decisions) == 4
    assert result.signal_delivery_enabled is False
    assert result.order_execution_enabled is False


def test_specialist_freshness_uses_ceiling_not_truncated_seconds():
    from app.research.adaptive_market_intelligence import SpecialistEvidence, SpecialistAgentSuite
    ctx, calendar_snapshot = bind_calendar_for_test(context())
    item = SpecialistEvidence("SCALP", "session_calendar", ctx.context_id,
        ("ev",), ("src",), "2026-12-19T07:44:59.500000Z", {
            "calendar_verified": True, "session_liquidity_score": .9,
            "candle_alignment_score": .9, "minutes_since_session_open": 10,
            "minutes_to_session_close": 120,
            "calendar_snapshot_id": calendar_snapshot.snapshot_id,
            "calendar_source_ids": list(calendar_snapshot.source_ids),
            "session": ctx.session})
    result = SpecialistAgentSuite().evaluate(ctx, [item])
    assert result[0].freshness_seconds == 901



def test_persistent_tool_registry_preserves_scoped_identifiers_and_versions():
    registry = SQLiteToolRegistry()
    london = tool()
    new_york = tool(tool_id="tool-newyork-release", sessions=("NEW_YORK",),
                    event_states=("RELEASE",), regimes=("VOLATILE",))
    registry.register(london, "2026-12-01T00:00:00Z")
    registry.register(new_york, "2026-12-01T00:00:00Z")
    loaded = registry.profiles()
    assert {profile.tool_id for profile in loaded} == {
        "tool-europe-trend", "tool-newyork-release"}
    assert [profile.tool_id for profile in registry.profiles_for_context(context())] == [
        "tool-europe-trend"]
    registry.close()


def test_persistent_tool_registry_rejects_duplicate_and_mutation():
    import sqlite3
    registry = SQLiteToolRegistry()
    profile = tool()
    registry.register(profile, "2026-12-01T00:00:00Z")
    try:
        registry.register(profile, "2026-12-02T00:00:00Z")
    except ValueError as exc:
        assert "TOOL_ID_VERSION_ALREADY_REGISTERED" in str(exc)
    else:
        raise AssertionError("duplicate tool version must fail")
    try:
        registry._db.execute("DELETE FROM adaptive_tool_registry")
    except sqlite3.IntegrityError as exc:
        assert "ADAPTIVE_TOOL_REGISTRY_APPEND_ONLY" in str(exc)
    else:
        raise AssertionError("tool registry must be immutable")
    registry.close()



def test_family_policy_can_be_specialized_by_session_event_and_regime():
    policies = [FamilyPolicy(family) for family in
                ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")]
    policies.append(FamilyPolicy("SCALP", minimum_confidence=.99,
        session="LONDON", event_state="NORMAL", regime="TRENDING"))
    result = CentralDecisionEngineer(policies).decide(context(), specialists(), [tool()])
    assert result.family_decisions["SCALP"].status == "WATCHLIST"
    assert result.audit["SCALP"]["minimum_confidence"] == .99
    assert result.family_decisions["SWING"].status == "WATCHLIST"


def test_family_policy_requires_unique_scoped_override_and_base_policy():
    policies = [FamilyPolicy(family) for family in
                ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")]
    policies.extend([
        FamilyPolicy("SCALP", minimum_confidence=.7, session="LONDON"),
        FamilyPolicy("SCALP", minimum_confidence=.8, session="LONDON"),
    ])
    try:
        CentralDecisionEngineer(policies)
    except ValueError as exc:
        assert "DUPLICATE_FAMILY_POLICY_SCOPE:SCALP" in str(exc)
    else:
        raise AssertionError("ambiguous scoped policies must fail")



def test_overlapping_equal_specificity_family_policies_fail_closed():
    policies = [FamilyPolicy(family) for family in
                ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")]
    policies.extend([
        FamilyPolicy("SCALP", minimum_confidence=.7, session="LONDON"),
        FamilyPolicy("SCALP", minimum_confidence=.8, regime="TRENDING"),
    ])
    try:
        CentralDecisionEngineer(policies).decide(context(), specialists(), [tool()])
    except ValueError as exc:
        assert "AMBIGUOUS_FAMILY_POLICY_FOR_CONTEXT:SCALP" in str(exc)
    else:
        raise AssertionError("ambiguous overlapping policies must fail")



def test_news_agent_computes_surprise_from_actual_forecast_and_event_scale():
    from app.research.adaptive_market_intelligence import (
        EconomicEvent, SpecialistAgentSuite,
    )
    ctx = context()
    event = EconomicEvent("eur-cpi", "Euro CPI", "EUR", "HIGH",
        "2026-12-19T07:59:00Z", "calendar-feed", "2026-12-19T08:00:00Z",
        actual=3.2, forecast=2.8, surprise_std=.2, currency_effect_sign=1)
    ctx = MarketContext(ctx.as_of, ctx.symbol, ctx.session, ctx.regime,
        "POST_EVENT", ctx.candles, (event,), "macro-1", "cross-1", "liq-1")
    item = specialist_evidence(ctx, "SCALP", "news_events", {
        "calendar_complete": True, "surprise_z_by_currency": {"EUR": 10, "USD": 0},
        "event_impact": "LOW", "release_uncertainty": .1})
    result = SpecialistAgentSuite().evaluate(ctx, [item])[0]
    assert result.direction == 1
    assert abs(result.facts["surprise_bias_z"] - 1.8) < 1e-12
    assert result.facts["event_impact"] == "HIGH"


def test_cross_asset_agent_computes_relationship_adjusted_confirmation():
    from app.research.adaptive_market_intelligence import SpecialistAgentSuite
    ctx = context()
    item = specialist_evidence(ctx, "SCALP", "cross_asset", {
        "target_returns_bps": [1, 2, 1, 3, 2],
        "related_returns_bps": {
            "DXY": [-1, -2, -1, -3, -2],
            "EURGBP": [1, 1, 2, 2, 3],
        },
        "relationship_signs": {"DXY": -1, "EURGBP": 1},
    })
    result = SpecialistAgentSuite().evaluate(ctx, [item])[0]
    assert result.direction == 1
    assert result.facts["independent_markets"] == 2
    assert result.facts["correlations"]["DXY"] < 0


def test_cross_asset_agent_rejects_unregistered_relationship_sign():
    from app.research.adaptive_market_intelligence import SpecialistAgentSuite
    ctx = context()
    item = specialist_evidence(ctx, "SCALP", "cross_asset", {
        "target_returns_bps": [1, 2, 1, 3, 2],
        "related_returns_bps": {"DXY": [-1, -2, -1, -3, -2], "EURGBP": [1, 1, 2, 2, 3]},
        "relationship_signs": {"DXY": 0, "EURGBP": 1},
    })
    try:
        SpecialistAgentSuite().evaluate(ctx, [item])
    except ValueError as exc:
        assert "CROSS_ASSET_RELATIONSHIP_SIGN_INVALID" in str(exc)
    else:
        raise AssertionError("unregistered relationship sign must fail")



def test_raw_event_surprise_uses_event_specific_currency_effect_sign():
    from app.research.adaptive_market_intelligence import SpecialistAgentSuite, SpecialistEvidence
    base = context(event_state="RELEASE")
    event = EconomicEvent("cpi-us", "US CPI", "USD", "HIGH",
        "2026-12-19T07:59:00Z", "calendar", "2026-12-19T08:00:00Z",
        actual=3.5, forecast=3.0, surprise_std=.5, currency_effect_sign=-1)
    ctx = MarketContext(base.as_of, base.symbol, base.session, base.regime,
        base.event_state, base.candles, (event,), "macro", "cross", "liq")
    evidence = SpecialistEvidence("SCALP", "news_events", ctx.context_id,
        ("news-ev",), ("calendar-src",), ctx.as_of, {
            "calendar_complete": True, "surprise_z_by_currency": {"USD": 99, "EUR": 0},
            "event_impact": "HIGH", "release_uncertainty": 0.0})
    assessment = SpecialistAgentSuite().evaluate(ctx, [evidence])[0]
    assert assessment.direction == 1  # adverse USD surprise weakens quote currency
    assert assessment.facts["fallback_aggregate_used"] is False
    assert assessment.facts["directionally_mapped_event_count"] == 1


def test_unmapped_raw_event_does_not_fall_back_to_vendor_bullish_surprise():
    from app.research.adaptive_market_intelligence import SpecialistAgentSuite, SpecialistEvidence
    base = context(event_state="RELEASE")
    event = EconomicEvent("unknown-event", "Unclassified release", "EUR", "HIGH",
        "2026-12-19T07:59:00Z", "calendar", "2026-12-19T08:00:00Z",
        actual=105, forecast=100, surprise_std=5)
    ctx = MarketContext(base.as_of, base.symbol, base.session, base.regime,
        base.event_state, base.candles, (event,), "macro", "cross", "liq")
    evidence = SpecialistEvidence("SCALP", "news_events", ctx.context_id,
        ("news-ev",), ("calendar-src",), ctx.as_of, {
            "calendar_complete": True, "surprise_z_by_currency": {"EUR": 3, "USD": -3},
            "event_impact": "HIGH", "release_uncertainty": 0.0})
    assessment = SpecialistAgentSuite().evaluate(ctx, [evidence])[0]
    assert assessment.direction == 0
    assert assessment.confidence == 0
    assert "UNMAPPED_EVENT_DIRECTION" in assessment.limitations
    assert assessment.facts["fallback_aggregate_used"] is False


def test_event_actual_cannot_be_observed_before_scheduled_release():
    event = EconomicEvent("early", "NFP", "USD", "HIGH",
        "2026-12-19T08:30:00Z", "calendar", "2026-12-19T08:00:00Z",
        actual=200, forecast=180, currency_effect_sign=1)
    try:
        event.validate(_aware_for_test("2026-12-19T08:30:00Z"))
    except ValueError as exc:
        assert "EVENT_ACTUAL_OBSERVED_BEFORE_SCHEDULED_TIME" in str(exc)
    else:
        raise AssertionError("early actual must be rejected")


def _aware_for_test(value):
    from datetime import datetime
    return datetime.fromisoformat(value.replace("Z", "+00:00"))



def test_full_market_cycle_requires_schedule_derived_session_snapshot():
    ctx = context()
    features = {
        "price_structure": {"closes": [1.1, 1.1001, 1.1002, 1.1003, 1.1004],
            "highs": [1.1001, 1.1002, 1.1003, 1.1004, 1.1005],
            "lows": [1.0999, 1.1, 1.1001, 1.1002, 1.1003]},
        "volatility_liquidity": {"atr_bps": 12, "spread_bps": 1,
            "realized_vol_bps": 10, "liquidity_score": .9, "volume_zscore": .4},
        "macro_indices": {"currency_strength": {"EUR": 10, "USD": -10},
            "rate_differential_bps": 100, "normalization_bps": 10},
        "news_events": {"calendar_complete": True,
            "surprise_z_by_currency": {}, "event_impact": "LOW",
            "release_uncertainty": .1},
        "cross_asset": {"confirmation_scores": {"DXY": .8, "EURGBP": .7}},
        "session_calendar": {"calendar_verified": True,
            "session_liquidity_score": .9, "candle_alignment_score": .9,
            "minutes_since_session_open": 10, "minutes_to_session_close": 100},
    }
    evidence = [specialist_evidence(ctx, family, role, features[role], family)
        for family in ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")
        for role in required_specialist_contracts()]
    try:
        run_market_intelligence_cycle(ctx, evidence, [])
    except ValueError as exc:
        assert "SESSION_CALENDAR_SNAPSHOT_REQUIRED_FOR_FULL_CYCLE" in str(exc)
    else:
        raise AssertionError("full cycle must require verified schedule snapshot")


def test_session_agent_rejects_mismatched_calendar_snapshot_id():
    from app.research.adaptive_market_intelligence import SpecialistAgentSuite
    from app.research.market_calendar import DSTSafeSessionCalendar, SessionSchedule
    ctx = context()
    schedule = SessionSchedule("LONDON", "Europe/London", (0,1,2,3,4),
        "08:00", "17:00", "calendar-feed", "v1")
    snapshot = DSTSafeSessionCalendar().classify("2026-12-21T08:00:00Z", [schedule])
    # Context timestamp is deliberately different; binding must fail before use.
    try:
        bind_session_calendar_snapshot(ctx, snapshot)
    except ValueError as exc:
        assert "SESSION_CALENDAR_AS_OF_MISMATCH" in str(exc)
    else:
        raise AssertionError("calendar timestamp mismatch must fail")



def test_adaptive_tool_gap_runs_persisted_event_scoped_invention_cycles():
    import sqlite3
    from app.research.adaptive_market_intelligence import run_adaptive_invention_pipeline
    from app.research.invention_cycle import Component
    from app.research.invention_registry import InventionRegistry
    ctx = context(event_state="RELEASE")
    result = CentralDecisionEngineer().decide(ctx, specialists(ctx), [])
    db = sqlite3.connect(":memory:")
    registry = InventionRegistry(db)
    components = [
        Component("atr", "indicator", "1", "ATR measures range", "ohlc", "atr"),
        Component("entropy", "science", "1", "Entropy measures uncertainty",
                  "returns", "entropy"),
    ]
    preregistrations = {
        request.request_id: {
            "baseline_id": f"baseline-{request.family}-{request.session}-{request.event_state}",
            "preregistration_id": f"prereg-{request.request_id}",
        } for request in result.invention_requests
    }
    pipeline = run_adaptive_invention_pipeline(
        result, components, preregistrations, registry)
    assert pipeline["requests_processed"] == 4
    assert all(row["candidate_inventions_count"] > 0 for row in pipeline["results"])
    assert all(row["event_state"] == "RELEASE" for row in pipeline["results"])
    assert all(row["production_promotion_enabled"] is False for row in pipeline["results"])
    assert registry.counts()["inventions"] > 0
    db.close()


def test_adaptive_invention_pipeline_waits_for_explicit_preregistration():
    import sqlite3
    from app.research.adaptive_market_intelligence import run_adaptive_invention_pipeline
    from app.research.invention_registry import InventionRegistry
    result = CentralDecisionEngineer().decide(context(), specialists(), [])
    db = sqlite3.connect(":memory:")
    registry = InventionRegistry(db)
    pipeline = run_adaptive_invention_pipeline(result, [], {}, registry)
    assert all(row["status"] == "AWAITING_PREREGISTRATION"
               for row in pipeline["results"])
    assert registry.counts()["inventions"] == 0
    db.close()



def test_tool_profile_is_instrument_scoped_and_not_reused_for_another_symbol():
    ctx = context()
    result = CentralDecisionEngineer().decide(ctx, specialists(), [
        tool(symbol="GBPUSD")])
    assert result.family_decisions["SCALP"].selected_tool_id is None
    assert "NO_APPROVED_TOOL_FOR_SESSION_EVENT_REGIME" in (
        result.family_decisions["SCALP"].reason_codes)



def _validated_invention_and_result():
    from app.research.invention_cycle import (
        Component, EvaluationResult, InventionComposer, InventionStatus,
        ResearchContext, ScientificGapDetector,
    )
    ctx = ResearchContext("SCALP", "EURUSD", "LONDON", "TRENDING",
                         "market-snapshot-1", "RELEASE")
    need = ScientificGapDetector().detect(ctx, {
        "evidence_ids": ["ev-approval-1"],
        "unresolved_scientific_gaps": [{
            "description": "Need a release-specific tool",
            "severity": .7, "target": "improve release-window net expectancy"}],
    })
    components = [
        Component("atr", "indicator", "1", "ATR baseline", "ohlc", "atr"),
        Component("entropy", "science", "1", "Entropy baseline", "returns", "entropy"),
    ]
    invention = InventionComposer().compose(
        need, components, "baseline-release", "prereg-release")[0]
    gates = {name: True for name in (
        "math", "statistics", "out_of_sample", "information_leakage",
        "temporal_alignment", "economic_net_costs", "baseline_comparison",
        "outcome_metrics_reconciled", "reproducibility", "evaluation_scope",
        "independent_holdout")}
    evaluation = EvaluationResult(invention.invention_id,
        InventionStatus.VALIDATION_CANDIDATE, gates, (),
        {"net_expectancy_bps": 4.0, "profit_factor": 2.0,
         "win_rate": .62, "coverage": .4, "drawdown": .1},
        250, True, False)
    return invention, evaluation


def approval_artifact(invention):
    return {
        "tool_id": "tool-eurusd-release-scalp-v1",
        "version": "1.0.0",
        "approval_artifact_id": "approval-artifact-release-1",
        "evaluator_id": "independent-evaluator-1",
        "reviewer_id": "human-reviewer-1",
        "approved_at": "2026-12-19T10:00:00Z",
        "minimum_oos_samples": 200,
        "evidence_bundle_id": "oos-holdout-bundle-release-1",
        "implementation_artifact_id": "implementation-commit-abc123",
        "implementation_sha256": "a" * 64,
        "result": "PASS",
        "invention_id": invention.invention_id,
        "preregistration_id": invention.preregistration_id,
        "baseline_id": invention.baseline_id,
        "family": invention.context.family,
        "symbol": invention.context.symbol,
        "session": invention.context.session,
        "event_state": invention.context.event_state,
        "regime": invention.context.regime,
        "sessions": [invention.context.session],
        "event_states": [invention.context.event_state],
        "regimes": [invention.context.regime],
    }


def test_only_separately_reviewed_implemented_invention_becomes_scoped_tool():
    from app.research.adaptive_market_intelligence import build_approved_tool_profile
    invention, evaluation = _validated_invention_and_result()
    profile = build_approved_tool_profile(invention, evaluation, approval_artifact(invention))
    assert profile.status == "APPROVED"
    assert profile.symbol == "EURUSD"
    assert profile.sessions == ("LONDON",)
    assert profile.event_states == ("RELEASE",)
    ctx = MarketContext("2026-12-19T08:00:00Z", "EURUSD", "LONDON", "TRENDING",
        "RELEASE", (CandleWindow("M5", "2026-12-19T07:55:00Z",
        "2026-12-19T08:05:00Z", "calendar"),))
    assert profile.eligible_for(ctx)


def test_tool_cannot_be_approved_from_rejected_evaluation_or_wrong_scope():
    from app.research.adaptive_market_intelligence import build_approved_tool_profile
    from app.research.invention_cycle import EvaluationResult, InventionStatus
    invention, evaluation = _validated_invention_and_result()
    rejected = EvaluationResult(invention.invention_id, InventionStatus.REJECTED,
        evaluation.gates, ("FAILED_GATE",), evaluation.metrics, evaluation.sample_size)
    try:
        build_approved_tool_profile(invention, rejected, approval_artifact(invention))
    except ValueError as exc:
        assert "TOOL_REQUIRES_VALIDATION_CANDIDATE" in str(exc)
    else:
        raise AssertionError("rejected invention cannot create an approved tool")
    artifact = approval_artifact(invention)
    artifact["event_state"] = "NORMAL"
    try:
        build_approved_tool_profile(invention, evaluation, artifact)
    except ValueError as exc:
        assert "TOOL_APPROVAL_SCOPE_MISMATCH" in str(exc)
    else:
        raise AssertionError("cross-event tool approval must fail")



def test_event_state_classifier_derives_pre_release_from_high_impact_schedule():
    event = EconomicEvent("us-cpi", "US CPI", "USD", "HIGH",
        "2026-12-19T08:20:00Z", "calendar-vendor", "2026-12-19T07:00:00Z")
    snapshot = classify_event_state("2026-12-19T08:00:00Z", [event],
        ("calendar-index",), relevant_currencies=("EUR", "USD"))
    assert snapshot.state == "PRE_EVENT"
    assert snapshot.trigger_event_ids == ("us-cpi",)
    assert snapshot.snapshot_id.startswith("EVT-")


def test_event_state_classifier_prioritizes_release_over_simultaneous_pre_event():
    released = EconomicEvent("nfp", "NFP", "USD", "HIGH",
        "2026-12-19T07:59:00Z", "calendar", "2026-12-19T08:00:00Z",
        actual=200, forecast=180, currency_effect_sign=1)
    upcoming = EconomicEvent("cpi", "CPI", "EUR", "HIGH",
        "2026-12-19T08:15:00Z", "calendar", "2026-12-19T07:00:00Z")
    snapshot = classify_event_state("2026-12-19T08:00:00Z",
        [released, upcoming], ("calendar-index",))
    assert snapshot.state == "RELEASE"
    assert snapshot.trigger_event_ids == ("nfp",)


def test_event_state_classifier_ignores_low_impact_and_unrelated_currency():
    low = EconomicEvent("low", "Low impact", "USD", "LOW",
        "2026-12-19T08:10:00Z", "calendar", "2026-12-19T07:00:00Z")
    unrelated = EconomicEvent("gbp", "UK CPI", "GBP", "HIGH",
        "2026-12-19T08:10:00Z", "calendar", "2026-12-19T07:00:00Z")
    snapshot = classify_event_state("2026-12-19T08:00:00Z",
        [low, unrelated], ("calendar-index",), relevant_currencies=("EUR", "USD"))
    assert snapshot.state == "NORMAL"
    assert snapshot.trigger_event_ids == ()
    assert snapshot.event_ids == ("gbp", "low")


def test_event_state_classifier_uses_actual_observation_time_for_post_event():
    event = EconomicEvent("rate", "Rate decision", "USD", "HIGH",
        "2026-12-19T07:30:00Z", "calendar", "2026-12-19T07:40:00Z",
        actual=4.5, forecast=4.25, currency_effect_sign=1)
    snapshot = classify_event_state("2026-12-19T08:00:00Z", [event],
        ("calendar-index",))
    assert snapshot.state == "POST_EVENT"
    assert snapshot.trigger_event_ids == ("rate",)


def test_event_state_binding_rejects_mismatched_event_ledger_and_time():
    event = EconomicEvent("nfp", "NFP", "USD", "HIGH",
        "2026-12-19T08:30:00Z", "calendar", "2026-12-19T07:00:00Z")
    ctx = MarketContext("2026-12-19T08:00:00Z", "EURUSD", "LONDON", "TRENDING",
        "NORMAL", (CandleWindow("M5", "2026-12-19T07:55:00Z",
        "2026-12-19T08:05:00Z", "calendar"),), (event,))
    snapshot = classify_event_state(ctx.as_of, [], ("calendar-index",))
    try:
        bind_event_state_snapshot(ctx, snapshot)
    except ValueError as exc:
        assert "EVENT_STATE_EVENT_LEDGER_MISMATCH" in str(exc)
    else:
        raise AssertionError("event ledger mismatch must fail")
    wrong_time = classify_event_state("2026-12-19T08:01:00Z", [event],
        ("calendar-index",))
    try:
        bind_event_state_snapshot(ctx, wrong_time)
    except ValueError as exc:
        assert "EVENT_STATE_AS_OF_MISMATCH" in str(exc)
    else:
        raise AssertionError("event snapshot timestamp mismatch must fail")


def test_full_market_cycle_requires_event_calendar_snapshot_even_if_no_release():
    ctx, session_snapshot = bind_calendar_for_test(context())
    try:
        run_market_intelligence_cycle(ctx, [], [])
    except ValueError as exc:
        assert "EVENT_CALENDAR_SNAPSHOT_REQUIRED_FOR_FULL_CYCLE" in str(exc)
    else:
        raise AssertionError("full cycle must require complete event calendar snapshot")



def test_news_agent_rejects_event_calendar_snapshot_or_source_mismatch():
    from app.research.adaptive_market_intelligence import SpecialistAgentSuite
    ctx, event_snapshot = bind_event_calendar_for_test(context())
    item = specialist_evidence(ctx, "SCALP", "news_events", {
        "calendar_complete": True,
        "event_calendar_snapshot_id": "wrong-snapshot",
        "event_calendar_source_ids": list(event_snapshot.source_ids),
        "surprise_z_by_currency": {}, "event_impact": "LOW",
        "release_uncertainty": .1})
    try:
        SpecialistAgentSuite().evaluate(ctx, [item])
    except ValueError as exc:
        assert "NEWS_EVENT_CALENDAR_SNAPSHOT_MISMATCH" in str(exc)
    else:
        raise AssertionError("news specialist must reject another event snapshot")


def test_event_calendar_completeness_and_source_are_mandatory():
    try:
        classify_event_state("2026-12-19T08:00:00Z", [], ("calendar",),
            calendar_complete=False)
    except ValueError as exc:
        assert "EVENT_CALENDAR_COMPLETENESS_UNCONFIRMED" in str(exc)
    else:
        raise AssertionError("incomplete event calendar must fail closed")
    try:
        classify_event_state("2026-12-19T08:00:00Z", [], ())
    except ValueError as exc:
        assert "EVENT_CALENDAR_SOURCE_MISSING" in str(exc)
    else:
        raise AssertionError("event calendar source must be explicit")


def test_event_state_classifier_does_not_infer_past_release_without_actual():
    event = EconomicEvent("past-release", "Past release", "USD", "HIGH",
        "2026-12-19T07:30:00Z", "calendar", "2026-12-19T07:00:00Z")
    try:
        classify_event_state("2026-12-19T08:00:00Z", [event], ("calendar",))
    except ValueError as exc:
        assert "PAST_EVENT_ACTUAL_MISSING" in str(exc)
    else:
        raise AssertionError("past event without actual must not be inferred")



def test_event_revision_ledger_preserves_as_known_schedule_corrections_and_cancellations():
    from app.research.market_calendar import (
        EconomicEventRevision, SQLiteEconomicEventLedger,
    )
    ledger = SQLiteEconomicEventLedger()
    ledger.append(EconomicEventRevision(
        "us-cpi", "rev-1", 1, "SCHEDULED", "US CPI", "USD", "HIGH",
        "2026-12-19T09:00:00Z", "calendar-vendor", "record-1",
        "2026-12-19T07:00:00Z", "2026-12-19T07:00:01Z", b'{"revision":1}',
        forecast=2.8))
    ledger.append(EconomicEventRevision(
        "us-cpi", "rev-2", 2, "SCHEDULED", "US CPI", "USD", "HIGH",
        "2026-12-19T09:30:00Z", "calendar-vendor", "record-2",
        "2026-12-19T07:30:00Z", "2026-12-19T07:30:01Z", b'{"revision":2}',
        forecast=2.9))
    before_correction = ledger.snapshot_as_of("2026-12-19T07:15:00Z")
    after_correction = ledger.snapshot_as_of("2026-12-19T07:45:00Z")
    assert before_correction.events[0].scheduled_at == "2026-12-19T09:00:00Z"
    assert after_correction.events[0].scheduled_at == "2026-12-19T09:30:00Z"
    assert before_correction.revision_ids == ("rev-1",)
    assert after_correction.revision_ids == ("rev-2",)
    ledger.append(EconomicEventRevision(
        "us-cpi", "rev-3", 3, "CANCELLED", "US CPI", "USD", "HIGH",
        "2026-12-19T09:30:00Z", "calendar-vendor", "record-3",
        "2026-12-19T08:00:00Z", "2026-12-19T08:00:01Z", b'{"revision":3}'))
    before_cancel_known = ledger.snapshot_as_of("2026-12-19T07:50:00Z")
    after_cancel_known = ledger.snapshot_as_of("2026-12-19T08:05:00Z")
    assert len(before_cancel_known.events) == 1
    assert after_cancel_known.events == ()
    assert after_cancel_known.revision_ids == ("rev-3",)
    ledger.close()


def test_event_revision_ledger_never_uses_release_actual_before_capture_time():
    from app.research.market_calendar import (
        EconomicEventRevision, SQLiteEconomicEventLedger,
    )
    ledger = SQLiteEconomicEventLedger()
    ledger.append(EconomicEventRevision(
        "nfp", "scheduled", 1, "SCHEDULED", "NFP", "USD", "HIGH",
        "2026-12-19T08:30:00Z", "calendar", "nfp-1",
        "2026-12-19T07:00:00Z", "2026-12-19T07:00:01Z", b'{"status":"scheduled"}',
        forecast=180))
    ledger.append(EconomicEventRevision(
        "nfp", "released", 2, "RELEASED", "NFP", "USD", "HIGH",
        "2026-12-19T08:30:00Z", "calendar", "nfp-2",
        "2026-12-19T08:30:00Z", "2026-12-19T08:30:05Z", b'{"status":"released"}',
        actual=200, forecast=180, surprise_std=20, currency_effect_sign=1))
    before = ledger.snapshot_as_of("2026-12-19T08:30:02Z")
    after = ledger.snapshot_as_of("2026-12-19T08:30:06Z")
    assert before.revision_ids == ("scheduled",)
    assert before.events[0].actual is None
    try:
        ledger.classify_as_of("2026-12-19T08:30:02Z", ("calendar-index",))
    except ValueError as exc:
        assert "PAST_EVENT_ACTUAL_MISSING" in str(exc)
    else:
        raise AssertionError("an unconfirmed past release must fail closed")
    assert after.revision_ids == ("released",)
    assert after.events[0].actual == 200
    event_state = ledger.classify_as_of("2026-12-19T08:30:06Z",
        ("calendar-index",), relevant_currencies=("USD",))
    assert event_state.state == "RELEASE"
    assert event_state.ledger_snapshot_id.startswith("EVL-")
    assert event_state.revision_ids == ("released",)
    ledger.close()


def test_event_revision_ledger_rejects_reversed_revision_and_mutation():
    import sqlite3
    from app.research.market_calendar import (
        EconomicEventRevision, SQLiteEconomicEventLedger,
    )
    ledger = SQLiteEconomicEventLedger()
    first = EconomicEventRevision(
        "rate", "r1", 1, "SCHEDULED", "Rate", "USD", "HIGH",
        "2026-12-19T10:00:00Z", "calendar", "rate-1",
        "2026-12-19T07:00:00Z", "2026-12-19T07:00:01Z", b'{"r":1}',
        forecast=4.5)
    ledger.append(first)
    reversed_revision = EconomicEventRevision(
        "rate", "r2", 2, "SCHEDULED", "Rate", "USD", "HIGH",
        "2026-12-19T10:00:00Z", "calendar", "rate-2",
        "2026-12-19T06:59:00Z", "2026-12-19T07:01:00Z", b'{"r":2}',
        forecast=4.6)
    try:
        ledger.append(reversed_revision)
    except ValueError as exc:
        assert "EVENT_REVISION_OBSERVATION_TIME_REVERSED" in str(exc)
    else:
        raise AssertionError("reversed revisions must fail")
    try:
        ledger._db.execute("DELETE FROM economic_event_revisions")
    except sqlite3.IntegrityError as exc:
        assert "ECONOMIC_EVENT_LEDGER_APPEND_ONLY" in str(exc)
    else:
        raise AssertionError("event history must be append-only")
    ledger.close()


def test_event_state_binding_preserves_event_ledger_revision_lineage():
    from app.research.market_calendar import (
        EconomicEventRevision, SQLiteEconomicEventLedger,
    )
    ledger = SQLiteEconomicEventLedger()
    ledger.append(EconomicEventRevision(
        "cpi", "cpi-r1", 1, "SCHEDULED", "CPI", "USD", "HIGH",
        "2026-12-19T08:20:00Z", "calendar", "cpi-1",
        "2026-12-19T07:00:00Z", "2026-12-19T07:00:01Z", b'{"cpi":1}',
        forecast=2.8))
    snapshot = ledger.classify_as_of("2026-12-19T08:00:00Z",
        ("calendar-index",), relevant_currencies=("USD",))
    ledger_snapshot = ledger.snapshot_as_of("2026-12-19T08:00:00Z")
    ctx = MarketContext("2026-12-19T08:00:00Z", "EURUSD", "LONDON", "TRENDING",
        "NORMAL", (CandleWindow("M5", "2026-12-19T07:55:00Z",
        "2026-12-19T08:05:00Z", "calendar"),), ledger_snapshot.events)
    bound = bind_event_state_snapshot(ctx, snapshot)
    assert bound.event_revision_ids == ("cpi-r1",)
    assert bound.event_ledger_snapshot_id == ledger_snapshot.snapshot_id
    assert bound.event_state == "PRE_EVENT"
    assert bound.context_id != ctx.context_id
    ledger.close()



def test_instrument_event_relevance_profile_is_explicit_and_symbol_scoped():
    event = EconomicEvent("us-cpi", "US CPI", "USD", "HIGH",
        "2026-12-19T08:20:00Z", "calendar", "2026-12-19T07:00:00Z")
    profile = approved_event_profile("EURUSD", "FX", ("EUR", "USD"), ("HIGH",),
        "instrument-exposure-map", "v1")
    snapshot = classify_event_state_for_instrument(
        "2026-12-19T08:00:00Z", [event], ("calendar-index",), profile)
    assert snapshot.state == "PRE_EVENT"
    assert snapshot.symbol == "EURUSD"
    assert snapshot.relevance_profile_id == profile.profile_id
    assert snapshot.relevance_profile_version == "v1"


def test_instrument_event_relevance_profile_does_not_apply_to_another_symbol():
    profile = approved_event_profile("EURUSD", "FX", ("EUR", "USD"), ("HIGH",),
        "instrument-exposure-map", "v1")
    snapshot = classify_event_state_for_instrument(
        "2026-12-19T08:00:00Z", [], ("calendar-index",), profile)
    ctx = MarketContext("2026-12-19T08:00:00Z", "GBPUSD", "LONDON", "TRENDING",
        "NORMAL", (CandleWindow("M5", "2026-12-19T07:55:00Z",
        "2026-12-19T08:05:00Z", "calendar"),))
    try:
        bind_event_state_snapshot(ctx, snapshot)
    except ValueError as exc:
        assert "EVENT_RELEVANCE_PROFILE_SYMBOL_MISMATCH" in str(exc)
    else:
        raise AssertionError("instrument event map must not cross symbols")


def test_full_market_cycle_requires_instrument_specific_event_exposure_profile():
    ctx, session_snapshot = bind_calendar_for_test(context())
    generic = classify_event_state(ctx.as_of, ctx.events, ("calendar",))
    ctx = bind_event_state_snapshot(ctx, generic)
    try:
        run_market_intelligence_cycle(ctx, [], [])
    except ValueError as exc:
        assert "INSTRUMENT_EVENT_RELEVANCE_PROFILE_REQUIRED" in str(exc)
    else:
        raise AssertionError("full cycle must require instrument event relevance")



def test_instrument_event_category_map_filters_irrelevant_macro_releases():
    cpi = EconomicEvent("us-cpi", "US CPI", "USD", "HIGH",
        "2026-12-19T08:20:00Z", "calendar", "2026-12-19T07:00:00Z",
        category="INFLATION")
    oil = EconomicEvent("oil-inventory", "Crude inventory", "USD", "HIGH",
        "2026-12-19T08:15:00Z", "energy-calendar", "2026-12-19T07:00:00Z",
        category="ENERGY_SUPPLY")
    profile = approved_event_profile("USOIL", "ENERGY", ("USD",), ("HIGH",),
        "energy-exposure-map", "v2", ("ENERGY_SUPPLY",))
    snapshot = classify_event_state_for_instrument(
        "2026-12-19T08:00:00Z", [cpi, oil], ("calendar-index",), profile)
    assert snapshot.state == "PRE_EVENT"
    assert snapshot.event_ids == ("oil-inventory", "us-cpi")
    assert snapshot.trigger_event_ids == ("oil-inventory",)
    assert snapshot.event_categories_considered == ("ENERGY_SUPPLY",)


def test_news_specialist_uses_only_events_allowed_by_bound_instrument_profile():
    from app.research.adaptive_market_intelligence import SpecialistAgentSuite
    cpi = EconomicEvent("cpi", "US CPI", "USD", "HIGH",
        "2026-12-19T07:59:00Z", "calendar", "2026-12-19T08:00:00Z",
        actual=3.5, forecast=3.0, surprise_std=.5, currency_effect_sign=-1,
        category="INFLATION")
    inventory = EconomicEvent("inventory", "Crude inventory", "USD", "HIGH",
        "2026-12-19T07:59:00Z", "energy-calendar", "2026-12-19T08:00:00Z",
        actual=2.0, forecast=1.0, surprise_std=1.0, currency_effect_sign=1,
        category="ENERGY_SUPPLY")
    base = MarketContext("2026-12-19T08:00:00Z", "USOIL", "LONDON", "VOLATILE",
        "NORMAL", (CandleWindow("M5", "2026-12-19T07:55:00Z",
        "2026-12-19T08:05:00Z", "calendar"),), (cpi, inventory),
        "macro", "cross", "liq")
    profile = approved_event_profile("USOIL", "ENERGY", ("USD",), ("HIGH",),
        "energy-exposure-map", "v2", ("ENERGY_SUPPLY",))
    snapshot = classify_event_state_for_instrument(
        base.as_of, base.events, ("calendar-index",), profile)
    ctx = bind_event_state_snapshot(base, snapshot)
    evidence = specialist_evidence(ctx, "SCALP", "news_events", {
        "calendar_complete": True,
        "event_calendar_snapshot_id": snapshot.snapshot_id,
        "event_calendar_source_ids": list(snapshot.source_ids),
        "surprise_z_by_currency": {"USD": 100},
        "event_impact": "HIGH", "release_uncertainty": 0.0})
    assessment = SpecialistAgentSuite().evaluate(ctx, [evidence])[0]
    assert assessment.facts["raw_event_count"] == 1
    assert assessment.facts["directionally_mapped_event_count"] == 1
    assert assessment.facts["unmapped_event_ids"] == ()


def test_event_revision_ledger_round_trips_event_category():
    from app.research.market_calendar import (
        EconomicEventRevision, SQLiteEconomicEventLedger,
    )
    ledger = SQLiteEconomicEventLedger()
    ledger.append(EconomicEventRevision(
        "oil-inventory", "oil-r1", 1, "SCHEDULED", "Crude inventory",
        "USD", "HIGH", "2026-12-19T08:20:00Z", "energy-calendar",
        "oil-record-1", "2026-12-19T07:00:00Z", "2026-12-19T07:00:01Z",
        b'{"event":"oil-inventory"}', forecast=1.0, category="ENERGY_SUPPLY"))
    snapshot = ledger.snapshot_as_of("2026-12-19T08:00:00Z")
    assert snapshot.events[0].category == "ENERGY_SUPPLY"
    ledger.close()



def test_event_relevance_registry_persists_exact_symbol_and_version():
    from app.research.event_relevance_registry import SQLiteEventRelevanceRegistry
    registry = SQLiteEventRelevanceRegistry()
    eurusd = approved_event_profile("EURUSD", "FX", ("EUR", "USD"), ("HIGH",),
        "exposure-review-board", "v1", ("INFLATION", "MONETARY_POLICY"))
    gbpusd = approved_event_profile("GBPUSD", "FX", ("GBP", "USD"), ("HIGH",),
        "exposure-review-board", "v1", ("INFLATION", "MONETARY_POLICY"))
    registry.register(eurusd, "2026-12-01T00:00:00Z")
    registry.register(gbpusd, "2026-12-01T00:00:00Z")
    loaded = registry.get("EURUSD", "v1")
    assert loaded.profile_id == eurusd.profile_id
    assert loaded.relevant_currencies == ("EUR", "USD")
    assert loaded.event_categories == ("INFLATION", "MONETARY_POLICY")
    assert registry.get("GBPUSD", "v1").profile_id == gbpusd.profile_id
    registry.close()


def test_event_relevance_registry_is_append_only_and_rejects_duplicate_versions():
    import sqlite3
    from app.research.event_relevance_registry import SQLiteEventRelevanceRegistry
    registry = SQLiteEventRelevanceRegistry()
    profile = approved_event_profile("EURUSD", "FX", ("EUR", "USD"), ("HIGH",),
        "exposure-review-board", "v1")
    registry.register(profile, "2026-12-01T00:00:00Z")
    try:
        registry.register(profile, "2026-12-02T00:00:00Z")
    except ValueError as exc:
        assert "EVENT_RELEVANCE_PROFILE_VERSION_ALREADY_REGISTERED" in str(exc)
    else:
        raise AssertionError("same profile version must not be overwritten")
    try:
        registry._db.execute("DELETE FROM instrument_event_relevance_profiles")
    except sqlite3.IntegrityError as exc:
        assert "EVENT_RELEVANCE_REGISTRY_APPEND_ONLY" in str(exc)
    else:
        raise AssertionError("profile registry must be append-only")
    registry.close()


def test_event_relevance_registry_requires_exact_version_not_implicit_latest():
    from app.research.event_relevance_registry import SQLiteEventRelevanceRegistry
    registry = SQLiteEventRelevanceRegistry()
    first = approved_event_profile("EURUSD", "FX", ("EUR", "USD"), ("HIGH",),
        "exposure-review-board", "v1")
    second = approved_event_profile("EURUSD", "FX", ("EUR", "USD"), ("HIGH", "MEDIUM"),
        "exposure-review-board", "v2")
    registry.register(first, "2026-12-01T00:00:00Z")
    registry.register(second, "2026-12-02T00:00:00Z")
    assert registry.get("EURUSD", "v1").profile_id == first.profile_id
    assert registry.get("EURUSD", "v2").profile_id == second.profile_id
    try:
        registry.get("EURUSD", "latest")
    except ValueError as exc:
        assert "EVENT_RELEVANCE_PROFILE_NOT_FOUND_OR_AMBIGUOUS" in str(exc)
    else:
        raise AssertionError("latest profile must never be guessed")
    registry.close()



def test_instrument_event_relevance_profile_requires_separate_review_attestation():
    unapproved = InstrumentEventRelevanceProfile(
        "EURUSD", "FX", ("EUR", "USD"), ("HIGH",),
        "unreviewed-map", "v1")
    try:
        classify_event_state_for_instrument(
            "2026-12-19T08:00:00Z", [], ("calendar",), unapproved)
    except ValueError as exc:
        assert "EVENT_RELEVANCE_PROFILE_APPROVAL_REQUIRED" in str(exc)
    else:
        raise AssertionError("unreviewed event relevance profile must not be used")


def test_instrument_event_relevance_approval_hash_and_scope_are_recomputed():
    from dataclasses import replace
    profile = approved_event_profile("EURUSD", "FX", ("EUR", "USD"),
        ("HIGH",), "review-board", "v1", ("INFLATION",))
    wrong_hash = replace(profile, approval_artifact_sha256="f" * 64)
    try:
        classify_event_state_for_instrument(
            "2026-12-19T08:00:00Z", [], ("calendar",), wrong_hash)
    except ValueError as exc:
        assert "EVENT_RELEVANCE_PROFILE_APPROVAL_HASH_MISMATCH" in str(exc)
    else:
        raise AssertionError("altered approval digest must fail")
    altered_artifact = dict(profile.approval_artifact)
    altered_artifact["asset_class"] = "ENERGY"
    wrong_scope = replace(profile, approval_artifact=altered_artifact)
    try:
        classify_event_state_for_instrument(
            "2026-12-19T08:00:00Z", [], ("calendar",), wrong_scope)
    except ValueError as exc:
        assert "EVENT_RELEVANCE_PROFILE_APPROVAL_HASH_MISMATCH" in str(exc)
    else:
        raise AssertionError("altered approval artifact must fail")



def test_event_relevance_profile_requires_preregistered_oos_evaluation_lineage():
    from dataclasses import replace
    profile = approved_event_profile("EURUSD", "FX", ("EUR", "USD"),
        ("HIGH",), "review-board", "v1")
    artifact = dict(profile.approval_artifact)
    artifact.pop("preregistration_id")
    canonical = json.dumps(artifact, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    missing_lineage = replace(profile, approval_artifact=artifact,
                              approval_artifact_sha256=digest)
    try:
        classify_event_state_for_instrument(
            "2026-12-19T08:00:00Z", [], ("calendar",), missing_lineage)
    except ValueError as exc:
        assert "EVENT_RELEVANCE_PROFILE_RESEARCH_LINEAGE_MISSING" in str(exc)
    else:
        raise AssertionError("event profile without preregistered evaluation must fail")


def test_event_relevance_profile_requires_independent_reviewer_and_oos_sample_floor():
    from dataclasses import replace
    profile = approved_event_profile("EURUSD", "FX", ("EUR", "USD"),
        ("HIGH",), "review-board", "v1")
    same_person_artifact = dict(profile.approval_artifact)
    same_person_artifact["evaluator_id"] = profile.reviewer_id
    same_person_artifact["oos_sample_size"] = 240
    same_person_artifact["minimum_oos_samples"] = 200
    digest = hashlib.sha256(json.dumps(same_person_artifact, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    same_person = replace(profile, approval_artifact=same_person_artifact,
                          approval_artifact_sha256=digest)
    try:
        classify_event_state_for_instrument(
            "2026-12-19T08:00:00Z", [], ("calendar",), same_person)
    except ValueError as exc:
        assert "EVENT_RELEVANCE_PROFILE_REVIEW_NOT_INDEPENDENT" in str(exc)
    else:
        raise AssertionError("evaluator and reviewer must be separate")

    small_artifact = dict(profile.approval_artifact)
    small_artifact["oos_sample_size"] = 20
    digest = hashlib.sha256(json.dumps(small_artifact, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    small_sample = replace(profile, approval_artifact=small_artifact,
                           approval_artifact_sha256=digest)
    try:
        classify_event_state_for_instrument(
            "2026-12-19T08:00:00Z", [], ("calendar",), small_sample)
    except ValueError as exc:
        assert "EVENT_RELEVANCE_PROFILE_OOS_SAMPLE_INSUFFICIENT" in str(exc)
    else:
        raise AssertionError("undersampled event profile must fail")
