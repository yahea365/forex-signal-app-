from unittest.mock import patch

from elia_ai_engine_v3 import Bar, MarketSnapshot, scalp, swing


def make_bars(count=40, breakout="BUY"):
    rows = []
    for i in range(count):
        close = 1.1000 + i * 0.00001
        rows.append(Bar(str(i), close - 0.0001, close + 0.0002,
                        close - 0.0002, close))
    previous = rows[-2]
    if breakout == "BUY":
        rows[-1] = Bar("last", previous.close, previous.high + 0.0003,
                       previous.low, previous.high + 0.0002)
    elif breakout == "SELL":
        rows[-1] = Bar("last", previous.close, previous.high,
                       previous.low - 0.0003, previous.low - 0.0002)
    return rows


def snapshot():
    return MarketSnapshot(
        symbol="EURUSD", bid=1.1000, ask=1.1001,
        m5=make_bars(breakout="BUY"), m15=make_bars(),
        h1=make_bars(breakout="BUY"), h4=make_bars(),
        d1=make_bars(breakout="SELL"), dxy_bias=0.0,
        news_risk=0.0, data_age_seconds=1.0, source="test"
    )


def test_swing_uses_h4_bias_and_allows_neutral_h1_trigger_with_d1_conflict():
    s = snapshot()

    def trend(rows):
        if rows is s.h4:
            return 1
        if rows is s.h1:
            return 0
        if rows is s.d1:
            return -1
        return 0

    def regime(rows):
        if rows is s.h4:
            return {"state": "TREND_UP", "adx": 25, "chop": 40, "efficiency": .4, "kama": 1}
        if rows is s.h1:
            return {"state": "TRANSITION", "adx": 18, "chop": 50, "efficiency": .3, "kama": 0}
        return {"state": "TREND_DOWN", "adx": 25, "chop": 40, "efficiency": .4, "kama": -1}

    with patch("elia_ai_engine_v3._quality", return_value=(True, [])), \
         patch("elia_ai_engine_v3._valid_bars", return_value=True), \
         patch("elia_ai_engine_v3._trend", side_effect=trend), \
         patch("elia_ai_engine_v3.market_regime", side_effect=regime), \
         patch("elia_ai_engine_v3._atr", return_value=.001), \
         patch("elia_ai_engine_v3._rsi", return_value=55), \
         patch("elia_ai_engine_v3._extension_atr", return_value=.5), \
         patch("elia_ai_engine_v3._volatility_ratio", return_value=1.0), \
         patch("elia_ai_engine_v3._cost_pips", return_value=.2):
        result = swing(s)

    assert result is not None
    assert result.direction == "BUY"
    assert result.aligned_with_macro_trend is False
    assert any("D1 خلاف جهت" in reason for reason in result.rationale)


def test_swing_still_blocks_clear_h1_opposition_to_h4():
    s = snapshot()

    def trend(rows):
        if rows is s.h4:
            return 1
        if rows is s.h1:
            return -1
        return 0

    regime = {"state": "TREND_UP", "adx": 25, "chop": 40, "efficiency": .4, "kama": 0}
    with patch("elia_ai_engine_v3._quality", return_value=(True, [])), \
         patch("elia_ai_engine_v3._valid_bars", return_value=True), \
         patch("elia_ai_engine_v3._trend", side_effect=trend), \
         patch("elia_ai_engine_v3.market_regime", return_value=regime):
        assert swing(s) is None


def test_scalp_keeps_cost_guard_and_minimum_reward_risk():
    s = snapshot()
    regime = {"state": "TREND_UP", "adx": 22, "chop": 45, "efficiency": .3, "kama": 1}
    with patch("elia_ai_engine_v3._quality", return_value=(True, [])), \
         patch("elia_ai_engine_v3._valid_bars", return_value=True), \
         patch("elia_ai_engine_v3.market_regime", return_value=regime), \
         patch("elia_ai_engine_v3._atr", return_value=.001), \
         patch("elia_ai_engine_v3._rsi", return_value=55), \
         patch("elia_ai_engine_v3._trend", return_value=1), \
         patch("elia_ai_engine_v3._cost_pips", return_value=.2):
        result = scalp(s)

    assert result is not None
    assert result.direction == "BUY"
    risk = abs(result.entry - result.stop_loss)
    reward = abs(result.take_profits[0] - result.entry)
    assert reward / risk >= 1.15
