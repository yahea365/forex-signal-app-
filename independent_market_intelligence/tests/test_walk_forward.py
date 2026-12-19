from dataclasses import replace

import pytest

from app.research.walk_forward import PredictionOutcome, evaluate_walk_forward, metrics


def row(i, split, win=True, prob=.65, net=4, timestamp=None):
    return PredictionOutcome(f"id-{i}", "SCALP", "EURUSD", "LONDON", "TREND",
        timestamp or f"2026-01-{i:02d}T10:00:00Z", prob, win, net, split, "pre-1", ("feed-1",))


def test_walk_forward_reports_oos_win_rate_net_expectancy_and_holdout():
    rows=[row(1,"TRAIN"),row(2,"VALIDATION"),row(3,"OOS"),row(4,"OOS",False,.35,-5),
          row(5,"HOLDOUT"),row(6,"HOLDOUT",False,.4,-2)]
    report=evaluate_walk_forward(rows,minimum_oos_n=2,minimum_holdout_n=2)
    assert report["oos"]["n"]==2
    assert report["oos"]["win_rate"]==.5
    assert report["oos"]["net_expectancy_bps"]==-0.5
    assert report["untouched_holdout"]["n"]==2
    assert report["production_promotion"] is False
    assert report["trade_execution_enabled"] is False
    assert report["gates"]["strict_chronological_splits"] is True


def test_walk_forward_requires_sample_size_and_sequential_time_splits():
    report=evaluate_walk_forward([row(1,"TRAIN"),row(2,"VALIDATION"),row(3,"OOS"),row(4,"HOLDOUT")])
    assert report["research_pass"] is False
    assert report["gates"]["oos_minimum_sample"] is False
    assert report["gates"]["untouched_holdout_minimum_sample"] is False


def test_walk_forward_rejects_mixed_family_and_duplicate_ids():
    rows=[row(1,"TRAIN"),row(2,"VALIDATION")]
    other=row(3,"OOS")
    other=replace(other,family="SWING")
    with pytest.raises(ValueError,match="Cannot pool"):
        evaluate_walk_forward(rows+[other])
    duplicate=row(1,"OOS")
    with pytest.raises(ValueError,match="Duplicate"):
        evaluate_walk_forward(rows+[duplicate])


def test_timezone_naive_and_invalid_timestamps_fail_closed():
    rows=[row(1,"TRAIN",timestamp="2026-01-01T10:00:00"),
          row(2,"VALIDATION"),row(3,"OOS"),row(4,"HOLDOUT")]
    with pytest.raises(ValueError,match="explicit timezone"):
        evaluate_walk_forward(rows)


def test_temporal_reversal_and_embargo_violation_are_rejected():
    reversed_rows=[row(1,"TRAIN"),row(3,"VALIDATION"),row(2,"OOS"),row(4,"HOLDOUT")]
    with pytest.raises(ValueError,match="overlap or reversal"):
        evaluate_walk_forward(reversed_rows)
    rows=[row(1,"TRAIN"),row(2,"VALIDATION"),row(3,"OOS"),row(4,"HOLDOUT")]
    with pytest.raises(ValueError,match="Embargo gap too short"):
        evaluate_walk_forward(rows,embargo_seconds=86401)


def test_metrics_include_profit_factor_and_peak_to_trough_drawdown():
    values=[row(1,"TRAIN",net=10),row(2,"TRAIN",net=-4),
            row(3,"TRAIN",net=-3),row(4,"TRAIN",net=5)]
    report=metrics(values)
    assert report["profit_factor"]==15/7
    assert report["max_drawdown_bps"]==7
    assert report["total_net_return_bps"]==8
