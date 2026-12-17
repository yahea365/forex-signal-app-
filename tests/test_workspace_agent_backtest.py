from workspace_agent.backtest import evaluate_ema_baseline

def candles(n=500):
    out=[]
    price=1.1
    for i in range(n):
        price += (0.00035 if (i//18)%2==0 else -0.00035)
        out.append({"ts":(i+1)*900000,"open":price,"high":price+0.0002,"low":price-0.0002,"close":price})
    return out

def test_backtest_requires_explicit_costs():
    result=evaluate_ema_baseline(candles(),round_trip_cost_pips=None,swap_pips_per_bar=None)
    assert result["status"]=="COSTS_NOT_CONFIGURED"

def test_backtest_is_holdout_and_never_approved():
    result=evaluate_ema_baseline(candles(),round_trip_cost_pips=1.2,swap_pips_per_bar=0.0,min_trades=1)
    assert result["holdout_start_ts"] > candles()[0]["ts"]
    assert result["costs_included"] is True
    assert result["approval"]=="NOT_APPROVED_RESEARCH_ONLY"
