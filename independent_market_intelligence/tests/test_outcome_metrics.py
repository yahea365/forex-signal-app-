import pytest

from app.research.outcome_metrics import compute_outcome_metrics


def trade(trade_id, timestamp, net, prefix):
    return {
        "trade_id": trade_id, "timestamp": timestamp,
        "gross_return_bps": net + 2, "spread_cost_bps": 1,
        "commission_cost_bps": .5, "slippage_cost_bps": .5,
        "financing_cost_bps": 0, "cost_model_id": "model",
        "cost_model_version": "v1", "source_ids": ["fills", "costs"],
        "closed": True,
    }


def fixtures():
    rows, opportunities = [], []
    for i, net in enumerate((5.0, -2.0, 3.0)):
        timestamp = f"2026-01-01T10:0{i}:00Z"
        candidate = trade(f"c{i}", timestamp, net, "c")
        baseline = trade(f"b{i}", timestamp, 1.0, "b")
        rows.append({"pair_id": f"p{i}", "timestamp": timestamp,
                     "candidate": candidate, "baseline": baseline})
        opportunities.append({
            "opportunity_id": f"o{i}", "timestamp": timestamp,
            "eligible": True, "accepted": True,
            "candidate_trade_id": f"c{i}", "source_ids": ["opportunity-feed"],
            "family": "SCALP", "symbol": "EURUSD",
            "session": "LONDON", "regime": "TRENDING",
        })
    opportunities.extend([{
        "opportunity_id": f"missed-{i}", "timestamp": f"2026-01-01T11:0{i}:00Z",
        "eligible": True, "accepted": False, "candidate_trade_id": "",
        "source_ids": ["opportunity-feed"], "family": "SCALP",
        "symbol": "EURUSD", "session": "LONDON", "regime": "TRENDING",
    } for i in range(3)])
    return rows, opportunities


def test_performance_metrics_are_recomputed_from_closed_net_trade_ledger():
    rows, opportunities = fixtures()
    result = compute_outcome_metrics(rows, opportunities, {
        "family": "SCALP", "symbol": "EURUSD", "session": "LONDON",
        "regime": "TRENDING"})
    assert result["sample_size"] == 3
    assert result["net_expectancy_bps"] == 2.0
    assert result["profit_factor"] == 4.0
    assert result["win_rate"] == 2 / 3
    assert result["coverage"] == .5
    assert result["drawdown"] > 0
    assert result["metrics_source"].startswith("RECOMPUTED_")


def test_metrics_reject_missing_or_unlinked_opportunity_evidence():
    rows, opportunities = fixtures()
    with pytest.raises(ValueError, match="OPPORTUNITY_LEDGER_MISSING"):
        compute_outcome_metrics(rows, None, {"family": "SCALP"})
    opportunities[0]["candidate_trade_id"] = "missing-trade"
    with pytest.raises(ValueError, match="ACCEPTED_OPPORTUNITY_TRADE_NOT_IN_COST_LEDGER"):
        compute_outcome_metrics(rows, opportunities, {
            "family": "SCALP", "symbol": "EURUSD", "session": "LONDON",
            "regime": "TRENDING"})


def test_metrics_reject_cross_scope_opportunities_and_duplicate_trade_links():
    rows, opportunities = fixtures()
    opportunities[0]["session"] = "NEW_YORK"
    with pytest.raises(ValueError, match="OPPORTUNITY_SCOPE_MISMATCH:session"):
        compute_outcome_metrics(rows, opportunities, {
            "family": "SCALP", "symbol": "EURUSD", "session": "LONDON",
            "regime": "TRENDING"})
    rows, opportunities = fixtures()
    opportunities[1]["candidate_trade_id"] = "c0"
    with pytest.raises(ValueError, match="CANDIDATE_TRADE_LINKED_TO_MULTIPLE_OPPORTUNITIES"):
        compute_outcome_metrics(rows, opportunities, {
            "family": "SCALP", "symbol": "EURUSD", "session": "LONDON",
            "regime": "TRENDING"})


def test_metrics_reject_missing_coverage_and_profit_factor_is_explicitly_defined():
    rows, opportunities = fixtures()
    opportunities = [row for row in opportunities if row["accepted"]]
    with pytest.raises(ValueError, match="OPPORTUNITY_LEDGER_DOES_NOT_COVER_ALL_CANDIDATE_TRADES"):
        compute_outcome_metrics(rows, opportunities[:2], {
            "family": "SCALP", "symbol": "EURUSD", "session": "LONDON",
            "regime": "TRENDING"})
    all_wins = [dict(row) for row in rows]
    for row in all_wins:
        row["candidate"] = dict(row["candidate"], gross_return_bps=7.0)
    # Net is recomputed as 5 bps on every trade; PF is deliberately marked undefined.
    result = compute_outcome_metrics(all_wins, opportunities, {
        "family": "SCALP", "symbol": "EURUSD", "session": "LONDON",
        "regime": "TRENDING"})
    assert result["profit_factor_defined"] is False
    assert result["profit_factor"] == 0.0
