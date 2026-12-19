import pytest

from app.research.cost_reconciliation import reconcile_costed_pairs


def leg(trade_id, *, gross=10, spread=1, commission=.5, slippage=.5,
        financing=0, timestamp="2026-01-01T10:00:00Z", sources=None,
        closed=True):
    return {
        "trade_id": trade_id, "timestamp": timestamp,
        "gross_return_bps": gross, "spread_cost_bps": spread,
        "commission_cost_bps": commission, "slippage_cost_bps": slippage,
        "financing_cost_bps": financing, "cost_model_id": "broker-cost-model",
        "cost_model_version": "v3", "source_ids": sources if sources is not None else ["fills", "broker-costs"],
        "closed": closed,
    }


def pair(pair_id="p1", timestamp="2026-01-01T10:00:00Z",
         candidate=None, baseline=None, **extra):
    result = {"pair_id": pair_id, "timestamp": timestamp,
              "candidate": candidate or leg("candidate-1"),
              "baseline": baseline or leg("baseline-1", gross=8)}
    result.update(extra)
    return result


def test_reconciles_gross_return_against_all_itemized_costs():
    rows, audit = reconcile_costed_pairs([
        pair(candidate=leg("c1", gross=10, spread=1, commission=.5,
                           slippage=.5, financing=-.25),
             baseline=leg("b1", gross=8, spread=1, commission=.5,
                          slippage=.25, financing=.25))
    ])
    assert rows[0].candidate_net_bps == 8.25
    assert rows[0].baseline_net_bps == 6.0
    assert audit["cost_arithmetic_recomputed"] is True
    assert audit["source_authenticity_proven"] is False
    assert len(audit["ledger_sha256"]) == 64


def test_missing_cost_ledger_fails_closed():
    with pytest.raises(ValueError, match="ITEMIZED_COST_LEDGER_MISSING"):
        reconcile_costed_pairs(None)


def test_missing_cost_component_or_source_is_rejected():
    incomplete = leg("c1")
    del incomplete["slippage_cost_bps"]
    with pytest.raises(ValueError, match="CANDIDATE_COST_FIELDS_MISSING"):
        reconcile_costed_pairs([pair(candidate=incomplete)])
    with pytest.raises(ValueError, match="COST_SOURCE_PROVENANCE_MISSING"):
        reconcile_costed_pairs([pair(candidate=leg("c2", sources=[]))])


def test_non_financing_costs_cannot_be_negative_but_financing_can_be_credit():
    with pytest.raises(ValueError, match="NON_FINANCING_COST_NEGATIVE"):
        reconcile_costed_pairs([pair(candidate=leg("c1", spread=-.1))])
    rows, _ = reconcile_costed_pairs([pair(candidate=leg("c2", financing=-2))])
    assert rows[0].candidate_net_bps == 10.0


def test_open_trade_future_timestamp_and_pair_timestamp_mismatch_are_rejected():
    with pytest.raises(ValueError, match="COST_OUTCOME_NOT_CLOSED"):
        reconcile_costed_pairs([pair(candidate=leg("c1", closed=False))])
    with pytest.raises(ValueError, match="COST_PAIR_TIMESTAMP_MISMATCH"):
        reconcile_costed_pairs([pair(candidate=leg("c2",
            timestamp="2026-01-01T10:01:00Z"))])


def test_duplicate_pairs_and_declared_net_mismatch_are_rejected():
    with pytest.raises(ValueError, match="DUPLICATE_COST_PAIR_ID"):
        reconcile_costed_pairs([pair(), pair()])
    with pytest.raises(ValueError, match="COST_NET_RECONCILIATION_MISMATCH"):
        reconcile_costed_pairs([pair(candidate_declared_net_bps=999)])


def test_timezone_and_non_finite_cost_inputs_are_rejected():
    with pytest.raises(ValueError, match="COST_TIMESTAMP_TIMEZONE_REQUIRED"):
        reconcile_costed_pairs([pair(timestamp="2026-01-01T10:00:00",
            candidate=leg("c1", timestamp="2026-01-01T10:00:00"))])
    with pytest.raises(ValueError, match="COST_COMPONENT_NON_FINITE"):
        reconcile_costed_pairs([pair(candidate=leg("c2", gross=float("nan")))])
