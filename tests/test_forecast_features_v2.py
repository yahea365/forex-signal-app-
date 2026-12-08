from types import SimpleNamespace as Bar
from app.forecast_features_v2 import move_activity_forecast, direction_activity_separation


def make_bars(n=100, step=0.0001, width=0.0002):
    rows = []
    price = 1.1
    for i in range(n):
        nxt = price + (step if i % 3 else -step)
        rows.append(Bar(time=str(i), open=price, high=max(price, nxt)+width,
                        low=min(price, nxt)-width, close=nxt))
        price = nxt
    return rows


def test_activity_unknown_for_short_history():
    assert move_activity_forecast(make_bars(20))["state"] == "UNKNOWN"


def test_activity_is_separate_from_direction_and_not_probability():
    result = direction_activity_separation(make_bars(100))
    assert "direction" in result and "move_activity" in result
    assert result["probability_claim"] is False
    assert "probability" not in result["move_activity"]


def test_spread_cost_gate_is_reported():
    result = move_activity_forecast(make_bars(100), spread_price=0.0005)
    assert result["cost_gate"] in ("HIGH_COST", "COST_OK")


def test_invalid_spread_fails_closed():
    result = move_activity_forecast(make_bars(100), spread_price=-1)
    assert result["state"] == "UNKNOWN"
    assert result["reason"] == "INVALID_SPREAD"
