import math
import pytest
from advanced_market_diagnostics_step61_70 import (
    validate_ohlc_rows, atr_value, rsi_divergence, liquidity_sweep,
    supply_demand_zones, structure_shift, volatility_regime,
    entry_extension_filter, net_reward_risk, position_size,
    purged_walk_forward_folds, evaluate_oos_gate,
)


def bars(n=140, drift=0.0002):
    rows=[]
    for i in range(n):
        c=1.1+i*drift+0.0003*math.sin(i/2)
        o=c-0.00005
        rows.append({"ts":i*300000,"open":o,"high":c+0.0002,"low":o-0.0002,"close":c,"complete":True})
    return rows


def test_ohlc_validation_rejects_open_or_unordered_bars():
    x=bars(3); x[-1]["complete"]=False
    with pytest.raises(ValueError): validate_ohlc_rows(x)
    x=bars(3); x[-1]["ts"]=x[-2]["ts"]
    with pytest.raises(ValueError): validate_ohlc_rows(x)


def test_atr_positive_and_rejects_short_history():
    assert atr_value(bars())>0
    with pytest.raises(ValueError): atr_value(bars(5))


def test_rsi_divergence_returns_context_not_signal():
    result=rsi_divergence(bars())
    assert result["state"] in {"NONE","BULLISH_REGULAR","BEARISH_REGULAR","CONFLICTING"}
    assert "timing guarantee" in result["warning"]


def test_liquidity_sweep_schema_and_confirmed_pivot_flag():
    result=liquidity_sweep(bars())
    assert result["state"] in {"NONE","BUY_SIDE_SWEEP","SELL_SIDE_SWEEP","BOTH"}
    assert result["confirmed_pivot_only"] is True


def test_supply_demand_zones_are_pivot_bands():
    result=supply_demand_zones(bars())
    assert "supply" in result and "demand" in result
    assert "NOT_ORDER_BLOCKS" in result["method"]


def test_structure_shift_rejects_bad_bias():
    with pytest.raises(ValueError): structure_shift(bars(),"UP")


def test_volatility_regime_is_classified():
    assert volatility_regime(bars())["state"] in {"LOW","NORMAL","HIGH"}


def test_late_entry_filter():
    assert entry_extension_filter(1.101,1.100,0.001)["allowed"] is True
    assert entry_extension_filter(1.103,1.100,0.001)["allowed"] is False


def test_net_rr_includes_all_costs():
    r=net_reward_risk(entry=1.1000,stop=1.0990,target=1.1020,side="BUY",pip_size=.0001,
                      spread_pips=.5,commission_pips_round_turn=.4,slippage_pips_round_turn=.2)
    assert r["round_turn_cost_pips"]==pytest.approx(1.1)
    assert r["net_reward_risk"]<2


def test_net_rr_rejects_wrong_side_levels():
    with pytest.raises(ValueError):
        net_reward_risk(entry=1.1,stop=1.101,target=1.102,side="BUY",pip_size=.0001)


def test_position_size_caps_risk_and_rounds_down():
    r=position_size(equity=1000,risk_fraction=.01,stop_pips=20,pip_value_per_standard_lot=10)
    assert r["allowed"] is True and r["lots"]==0.05
    assert r["estimated_cash_risk"]<=10


def test_position_size_rejects_risk_above_one_percent():
    with pytest.raises(ValueError):
        position_size(equity=1000,risk_fraction=.02,stop_pips=20,pip_value_per_standard_lot=10)


def test_position_size_below_minimum_returns_not_allowed():
    r=position_size(equity=10,risk_fraction=.005,stop_pips=100,pip_value_per_standard_lot=10)
    assert r["allowed"] is False and r["lots"]==0


def test_walkforward_folds_are_chronological_and_purged():
    folds=purged_walk_forward_folds(1000,embargo_rows=5)
    assert folds
    for f in folds:
        assert f["train_end"]==f["embargo_start"]
        assert f["embargo_end"]==f["test_start"]
        assert f["test_start"]-f["train_end"]==5


def test_walkforward_rejects_bad_config():
    with pytest.raises(ValueError): purged_walk_forward_folds(10)


def test_oos_gate_fails_closed_without_folds():
    r=evaluate_oos_gate([])
    assert r["approved_for_live"] is False and r["status"]=="NOT_EVALUABLE"


def test_oos_gate_research_pass_never_authorizes_live():
    folds=[{"trades":30,"net_r":4,"profit_factor":1.3,"max_drawdown_r":3} for _ in range(4)]
    r=evaluate_oos_gate(folds,min_trades=100,min_positive_folds=4)
    assert r["status"]=="RESEARCH_PASS"
    assert r["approved_for_live"] is False


def test_oos_gate_rejects_weak_folds():
    folds=[{"trades":30,"net_r":-1,"profit_factor":.8,"max_drawdown_r":12} for _ in range(4)]
    r=evaluate_oos_gate(folds,min_trades=100,min_positive_folds=4)
    assert r["status"]=="RESEARCH_FAIL" and r["reasons"]


def test_oos_gate_rejects_nonfinite_metrics():
    r=evaluate_oos_gate([{"trades":100,"net_r":float("nan"),"profit_factor":1.2,"max_drawdown_r":2}])
    assert r["status"]=="NOT_EVALUABLE"
