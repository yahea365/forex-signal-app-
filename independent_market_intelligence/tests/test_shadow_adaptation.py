from app.research.shadow_adaptation import (
    OpportunityRecord, ShadowOutcome, ShadowPerformanceLedger,
    audit_opportunities, recommend_context_tool,
)


def outcome(i, tool, net, family="SCALP", session="LONDON", regime="TREND"):
    return ShadowOutcome(
        outcome_id=f"o-{i}", candidate_id=f"c-{i}", snapshot_id=f"s-{i}",
        family=family, symbol="EURUSD", session=session, regime=regime,
        tool_id=tool, entry_time="2026-01-01T10:00:00Z",
        exit_time="2026-01-01T10:05:00Z", result="WIN" if net > 0 else "LOSS",
        gross_return_bps=net+2, spread_bps=1, commission_bps=.5,
        slippage_bps=.5, swap_bps=0, is_oos=True, closed=True,
        preregistration_id="pre-1", source_ids=("feed-1",))


def test_ledger_deduplicates_and_calculates_net_after_all_costs():
    ledger = ShadowPerformanceLedger()
    x = outcome(1, "base", 10)
    assert ledger.record(x) is True
    assert ledger.record(x) is False
    summary = ledger.summarize(ledger.query("SCALP", "EURUSD", "LONDON", "TREND"))
    assert summary["n"] == 1
    assert summary["mean_net_bps"] == 10


def test_ledger_rejects_open_and_in_sample_results():
    x = outcome(1, "base", 5)
    object.__setattr__(x, "closed", False)
    try:
        ShadowPerformanceLedger().record(x)
    except ValueError as exc:
        assert "closed" in str(exc)
    else:
        raise AssertionError("open outcome should not enter ledger")


def test_context_query_never_crosses_family_session_or_regime():
    ledger = ShadowPerformanceLedger()
    ledger.record(outcome(1, "base", 1))
    ledger.record(outcome(2, "base", 2, family="SWING"))
    ledger.record(outcome(3, "base", 3, session="NEW_YORK"))
    ledger.record(outcome(4, "base", 4, regime="RANGE"))
    assert len(ledger.query("SCALP", "EURUSD", "LONDON", "TREND")) == 1


def test_opportunity_audit_reports_missed_and_weak_without_suppressing():
    rows = [
        OpportunityRecord("a", "SCALP", "EURUSD", "LONDON", "TREND", "s1", "c1",
                          "MISSED", "NOT_SELECTED", 8, True, True),
        OpportunityRecord("b", "SCALP", "EURUSD", "LONDON", "TREND", "s2", "c2",
                          "WEAK_ACCEPTED", "LOW_CONFIDENCE", -4, True, True),
        OpportunityRecord("c", "SWING", "EURUSD", "NY", "RANGE", "s3", "c3",
                          "REJECTED", "REGIME_GATE", None, False, False),
    ]
    report = audit_opportunities(rows)
    assert report["missed_closed_oos_n"] == 1
    assert report["missed_oos_mean_bps"] == 8
    assert report["weak_accepted_closed_oos_n"] == 1
    assert report["rejection_reasons"]["REGIME_GATE"] == 1
    assert report["candidate_suppression_enabled"] is False


def test_adaptation_requires_large_context_local_sample_and_positive_ci():
    outcomes = [outcome(i, "base", 1) for i in range(120)]
    outcomes += [outcome(1000+i, "challenger", 5) for i in range(120)]
    result = recommend_context_tool(outcomes, "base", minimum_n=100)
    assert result["recommended_challenger"] == "challenger"
    assert result["no_automatic_switch"] is True
    assert result["production_promotion"] is False


def test_short_win_streak_is_not_enough_to_recommend_challenger():
    outcomes = [outcome(i, "base", 1) for i in range(150)]
    outcomes += [outcome(1000+i, "challenger", 20) for i in range(4)]
    result = recommend_context_tool(outcomes, "base", minimum_n=100)
    assert result["recommended_challenger"] is None
    assert result["recommendation_status"] == "KEEP_INCUMBENT_COLLECT_MORE"


def test_adaptive_comparison_rejects_pooled_contexts():
    outcomes = [outcome(1, "base", 1), outcome(2, "base", 2, family="SWING")]
    try:
        recommend_context_tool(outcomes, "base")
    except ValueError as exc:
        assert "pool contexts" in str(exc)
    else:
        raise AssertionError("cross-family pooling must fail")
