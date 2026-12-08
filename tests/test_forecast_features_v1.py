from types import SimpleNamespace as Bar

from app.forecast_features_v1 import liquidity_sweep, directional_change, horizon_bias, ensemble_forecast


def bars_from_closes(closes):
    return [Bar(time=str(i), open=x, high=x + 0.0005, low=x - 0.0005, close=x)
            for i, x in enumerate(closes)]


def test_sweep_requires_closed_bar_reclaim_and_excludes_signal_bar_from_level():
    data = bars_from_closes([1.1000 + i * 0.0001 for i in range(35)])
    prior_low = min(x.low for x in data[-21:-1])
    last = Bar(time="last", open=prior_low + 0.0001, high=prior_low + 0.0008,
               low=prior_low - 0.0005, close=prior_low + 0.0002)
    result = liquidity_sweep(data[:-1] + [last], lookback=20)
    assert result["bias"] == "BUY"
    assert result["state"] == "SELL_SIDE_SWEEP_RECLAIM"


def test_no_sweep_when_price_does_not_reclaim_level():
    data = bars_from_closes([1.1000 + i * 0.0001 for i in range(35)])
    result = liquidity_sweep(data, lookback=20)
    assert result["bias"] == "WAIT"


def test_invalid_or_short_data_fails_closed():
    assert liquidity_sweep([], lookback=20)["state"] == "UNKNOWN"
    assert directional_change([])["state"] == "UNKNOWN"


def test_directional_change_detects_confirmed_reversal():
    closes = [1.1000 + i * 0.0002 for i in range(25)] + [1.1048 - i * 0.0003 for i in range(10)]
    result = directional_change(bars_from_closes(closes), threshold_atr=0.5)
    assert result["state"] == "DOWN_CONFIRMED"
    assert result["direction"] == -1


def test_horizon_bias_is_not_confident_on_choppy_data():
    closes = [1.1000 + (0.0002 if i % 2 else -0.0002) for i in range(30)]
    result = horizon_bias(bars_from_closes(closes))
    assert result["direction"] == 0


def test_ensemble_weights_longer_horizons_and_reports_coverage():
    h1 = bars_from_closes([1.1 + i * 0.0001 for i in range(30)])
    h4 = bars_from_closes([1.1 + i * 0.0002 for i in range(30)])
    d1 = bars_from_closes([1.1 + i * 0.0003 for i in range(30)])
    result = ensemble_forecast(h1, h4, d1)
    assert result["label"] == "UP"
    assert result["bias"] == 1
    assert result["coverage"] == 1.0
    assert "probability" not in result
