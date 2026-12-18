from scripts.analyze_four_family_exit_geometry import _counterfactual, _pre_entry_context
from scripts.replay_four_family_shadow import Bar


def test_fixed_r_counterfactual_resolves_same_bar_stop_and_target_as_stop():
    bid = [Bar(0, 1.0, 1.012, 0.988, 1.001)]
    ask = [Bar(0, 1.002, 1.014, 0.990, 1.003)]
    result = _counterfactual(1.002, 0.992, 0.01, "BUY", bid, ask, 0.0001)
    assert result["status"] == "STOP_AMBIGUOUS_BAR_CONSERVATIVE"
    assert result["gross_pips"] < 0


def test_pre_entry_context_uses_only_bars_before_entry():
    rows = [Bar(i, 1.0 + i * 0.001, 1.01 + i * 0.001,
                0.99 + i * 0.001, 1.0 + i * 0.001) for i in range(40)]
    result = _pre_entry_context(rows, 35, 1.035, "BUY", 0.0001)
    assert result["return_1_bars_pips"] == 10.0
    assert result["return_4_bars_pips"] == 40.0
    assert result["entry_position_in_prior_32bar_range"] is not None
