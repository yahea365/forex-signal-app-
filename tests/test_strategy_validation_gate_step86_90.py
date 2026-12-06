import math
import pytest
from strategy_validation_gate_step86_90 import (
    GatePolicy, summarize_returns, evaluate_research_gate,
)


def _good_folds():
    return [[2.0, 1.0, -0.5] for _ in range(6)]


def test_summary_reports_pf_median_and_drawdown():
    m = summarize_returns([2, -1, 3, -4])
    assert m['n'] == 4
    assert m['net_pips'] == 0
    assert m['profit_factor'] == pytest.approx(5/5)
    assert m['median_pips'] == pytest.approx(0.5)
    assert m['max_drawdown_pips'] == 4


def test_non_finite_returns_rejected():
    with pytest.raises(ValueError):
        summarize_returns([1, math.nan])


def test_missing_cost_stress_fails_closed():
    out = evaluate_research_gate(fold_returns=_good_folds(), cost_scenarios={})
    assert out['status'] == 'RESEARCH_HOLD'
    assert out['reasons'] == ['REQUIRED_COST_STRESS_SCENARIO_MISSING']
    assert out['approved_for_live'] is False


def test_insufficient_folds_fails_closed():
    out = evaluate_research_gate(fold_returns=[[1, 2]] * 5,
                                 cost_scenarios={1.0: [1, 2] * 5})
    assert out['status'] == 'RESEARCH_HOLD'
    assert out['reasons'] == ['INSUFFICIENT_OOS_FOLDS']


def test_mismatched_cost_trade_count_rejected():
    with pytest.raises(ValueError):
        evaluate_research_gate(fold_returns=_good_folds(), cost_scenarios={1.0: [1]})


def test_profitable_synthetic_fixture_can_only_get_research_pass():
    folds = _good_folds()
    all_returns = [v for f in folds for v in f]
    stressed = [v - 0.1 for v in all_returns]
    policy = GatePolicy(min_total_trades=10, min_positive_folds=5,
                        min_profit_factor=1.1, max_drawdown_pips=10)
    out = evaluate_research_gate(fold_returns=folds,
                                 cost_scenarios={1.0: stressed}, policy=policy)
    assert out['status'] == 'RESEARCH_PASS'
    assert out['approved_for_live'] is False
    assert out['signal_eligible'] is False
    assert out['execution_enabled'] is False


def test_realistic_cost_stress_loss_holds_even_if_base_positive():
    folds = _good_folds()
    all_returns = [v for f in folds for v in f]
    policy = GatePolicy(min_total_trades=10, min_positive_folds=5,
                        min_profit_factor=1.0, max_drawdown_pips=100)
    out = evaluate_research_gate(fold_returns=folds,
                                 cost_scenarios={1.0: [v - 3 for v in all_returns]},
                                 policy=policy)
    assert out['status'] == 'RESEARCH_HOLD'
    assert 'COST_STRESS_NOT_PROFITABLE' in out['reasons']


def test_real_strategy_sample_sizes_do_not_meet_default_gate():
    # The historic OOS strategy groups contain 111, 34, 117 and 38 trades;
    # the swing groups fail the minimum count even before other criteria.
    for n in (111, 34, 117, 38):
        folds = [[1.0] * max(1, n // 6) for _ in range(6)]
        flat = [v for f in folds for v in f]
        if len(flat) < n:
            folds[-1].extend([1.0] * (n-len(flat)))
            flat = [v for f in folds for v in f]
        # Even with artificially positive base returns, a severe cost stress
        # must block; low-count swing samples also fail the trade-count gate.
        stressed = [v - 2.0 for v in flat]
        out = evaluate_research_gate(fold_returns=folds,
                                     cost_scenarios={1.0: stressed})
        assert out['status'] == 'RESEARCH_HOLD'
        if n < 100:
            assert 'INSUFFICIENT_TRADE_COUNT' in out['reasons']
        else:
            assert 'COST_STRESS_NOT_PROFITABLE' in out['reasons']


def test_no_trade_sample_does_not_pass():
    out = evaluate_research_gate(fold_returns=[[0] * 20 for _ in range(6)],
                                 cost_scenarios={1.0: [0] * 120})
    assert out['status'] == 'RESEARCH_HOLD'
    assert 'BASE_PROFIT_FACTOR_BELOW_THRESHOLD' in out['reasons']
