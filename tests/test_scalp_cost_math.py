from app.elia_ai_engine_v3 import _scalp_cost_metrics, _scalp_scores


def test_scalp_cost_ratio_is_not_a_tautology():
    stop, target, ratio = _scalp_cost_metrics(atr=0.0001, pip=0.0001, cost_price=0.0002)
    assert round(stop, 7) == 0.0004
    assert round(target, 7) == 0.00052
    assert ratio > 0.35


def test_scalp_cost_ratio_allows_normal_spread_and_reasonable_target():
    _stop, target, ratio = _scalp_cost_metrics(atr=0.0001, pip=0.0001, cost_price=0.0001)
    assert target > 0
    assert ratio < 0.35



def test_impulse_rsi_band_always_receives_its_confirmation_score():
    buy_score, sell_score = _scalp_scores(False, False, True, False, 65.0)
    assert buy_score == 2.5
    assert sell_score == 0.0


def test_sell_impulse_rsi_band_is_not_cancelled_by_sweep_bonus_band():
    buy_score, sell_score = _scalp_scores(False, False, False, True, 32.0)
    assert buy_score == 0.0
    assert sell_score == 2.5


def test_sweep_without_rsi_confirmation_does_not_get_impulse_bonus():
    buy_score, sell_score = _scalp_scores(True, False, False, False, 70.0)
    assert buy_score == 2.0
    assert sell_score == 0.0
