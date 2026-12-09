from app.elia_ai_engine_v3 import _scalp_cost_metrics


def test_scalp_cost_ratio_is_not_a_tautology():
    stop, target, ratio = _scalp_cost_metrics(atr=0.0001, pip=0.0001, cost_price=0.0002)
    assert round(stop, 7) == 0.0004
    assert round(target, 7) == 0.00052
    assert ratio > 0.35


def test_scalp_cost_ratio_allows_normal_spread_and_reasonable_target():
    _stop, target, ratio = _scalp_cost_metrics(atr=0.0001, pip=0.0001, cost_price=0.0001)
    assert target > 0
    assert ratio < 0.35
