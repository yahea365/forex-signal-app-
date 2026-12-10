from types import SimpleNamespace as Bar
from app.market_path_v3 import assess_market_path


def make_bars(n=100, drift=0.0001, width=0.0002):
    rows, price = [], 1.1
    for i in range(n):
        nxt = price + drift
        rows.append(Bar(open=price, high=max(price, nxt)+width,
                        low=min(price, nxt)-width, close=nxt))
        price = nxt
    return rows


def test_aligned_trend_reports_direction_without_probability():
    result = assess_market_path(make_bars(), spread_price=0.00001)
    assert result["regime"] == "TRENDING_UP"
    assert result["bias"] == "BUY"
    assert result["probability_claim"] is False


def test_choppy_market_waits():
    rows, price = [], 1.1
    for i in range(100):
        nxt = price + (0.0002 if i % 2 else -0.0002)
        rows.append(Bar(open=price, high=max(price, nxt)+0.0001,
                        low=min(price, nxt)-0.0001, close=nxt))
        price = nxt
    assert assess_market_path(rows)["bias"] == "WAIT"


def test_high_spread_blocks_direction():
    result = assess_market_path(make_bars(), spread_price=0.01)
    assert result["cost_gate"] == "HIGH_COST"
    assert result["bias"] == "WAIT"


def test_invalid_spread_fails_closed():
    result = assess_market_path(make_bars(), spread_price=-1)
    assert result["bias"] == "WAIT"
    assert result["cost_gate"] == "INVALID"


def test_missing_bar_fields_fails_closed():
    assert assess_market_path([Bar(open=1, high=1, low=1, close=1)] * 100)["regime"] == "UNKNOWN"
