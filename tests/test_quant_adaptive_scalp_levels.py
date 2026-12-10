from app.elia_ai_engine_v3 import Bar
from app.elia_v3_adapter import _adaptive_scalp_levels


def _bars():
    rows = []
    price = 1.1000
    for i in range(20):
        open_price = price
        close = price + (0.00010 if i % 2 == 0 else -0.00004)
        rows.append(Bar(time=str(i), open=open_price, high=max(open_price, close) + 0.00008,
                        low=min(open_price, close) - 0.00008, close=close))
        price = close
    return rows


def test_scalp_levels_are_candle_based_without_lot_or_cash_targets():
    signal = {"engine": "SCALP", "direction": "BUY", "entry": 1.1010,
              "stop_loss": 1.1008, "take_profits": [1.1012, 1.1014]}
    result = _adaptive_scalp_levels(signal, _bars(), {"events": []}, 2_000_000)
    assert result["applied"] is True
    assert result["cash_target_used"] is False
    assert result["lot_size_used"] is False
    assert result["risk_model"] == "MAX_ATR14_AND_EWMA_LOG_RETURN_SIGMA_SQRT14"
    assert result["ewma_log_return_sigma"] is not None
    assert result["volatility_floor"] >= result["atr"]
    assert signal["stop_loss"] < 1.1010
    assert all(value > 1.1010 for value in signal["take_profits"])


def test_high_impact_news_adds_only_a_modest_scalp_buffer():
    bars = _bars()
    normal = {"engine": "SCALP", "direction": "BUY", "entry": 1.1010,
              "stop_loss": 1.1000, "take_profits": [1.1020]}
    event = {"engine": "SCALP", "direction": "BUY", "entry": 1.1010,
             "stop_loss": 1.1000, "take_profits": [1.1020]}
    now = 2_000_000
    _adaptive_scalp_levels(normal, bars, {"events": []}, now)
    news_result = _adaptive_scalp_levels(
        event, bars, {"events": [{"impact": "high", "event_at_ms": now + 5 * 60_000}]}, now
    )
    assert news_result["high_impact_event_nearby"] is True
    assert event["stop_loss"] < normal["stop_loss"]
    assert event["take_profits"][0] > normal["take_profits"][0]


def test_non_scalp_signals_are_not_changed():
    signal = {"engine": "SWING", "direction": "BUY", "entry": 1.1,
              "stop_loss": 1.09, "take_profits": [1.12]}
    before = dict(signal)
    result = _adaptive_scalp_levels(signal, _bars(), {}, 2_000_000)
    assert result == {"applied": False, "reason": "NON_SCALP"}
    assert signal == before
