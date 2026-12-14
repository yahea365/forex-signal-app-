from app.quant_lab.smart_trailing_stop import TrailingInput, evaluate_trailing_suggestion


def sample(**changes):
    values = dict(signal_id="sig-1", pair="EURUSD", direction="BUY",
                  entry=1.1000, current_stop=1.0980, initial_stop=1.0980,
                  bid=1.1020, ask=1.1021, atr=0.0010,
                  swing_low=1.1010, swing_high=1.1030, cost_buffer=0.0001)
    values.update(changes)
    return TrailingInput(**values)


def test_adaptive_activation_waits_until_threshold():
    result = evaluate_trailing_suggestion(sample(bid=1.1005))
    assert result.status == "WAITING_FOR_ADAPTIVE_ACTIVATION"
    assert result.suggested_stop is None
    assert result.execution_enabled is False


def test_buy_returns_improving_cost_protected_suggestion_only():
    result = evaluate_trailing_suggestion(sample())
    assert result.status == "SUGGESTION_READY"
    assert result.suggested_stop > 1.1001
    assert result.suggested_stop > 1.0980
    assert result.mode == "SUGGEST_ONLY"
    assert result.execution_enabled is False
    assert "MANUAL_APPROVAL_REQUIRED" in result.reason_codes


def test_sell_stop_moves_down_and_stays_above_market():
    result = evaluate_trailing_suggestion(sample(
        direction="SELL", entry=1.1000, current_stop=1.1020,
        initial_stop=1.1020, bid=1.0980, ask=1.0981,
        swing_high=1.0990, swing_low=1.0970))
    assert result.status == "SUGGESTION_READY"
    assert result.suggested_stop < 1.1020
    assert result.suggested_stop > 1.0981


def test_never_suggests_looser_stop():
    result = evaluate_trailing_suggestion(sample(current_stop=1.1018))
    assert result.status == "NO_IMPROVEMENT"
    assert result.suggested_stop is None


def test_invalid_or_missing_market_structure_fails_closed():
    result = evaluate_trailing_suggestion(sample(swing_low=None))
    assert result.status == "NO_SUGGESTION"
    assert result.reason_codes == ("MISSING_CONFIRMED_SWING_LOW",)


def test_invalid_spread_or_direction_fails_closed():
    assert evaluate_trailing_suggestion(sample(bid=1.103, ask=1.102)).status == "NO_SUGGESTION"
    assert evaluate_trailing_suggestion(sample(direction="HOLD")).status == "NO_SUGGESTION"



def test_rejects_initial_stop_on_wrong_side_of_entry():
    buy = evaluate_trailing_suggestion(sample(initial_stop=1.1010))
    assert buy.status == "NO_SUGGESTION"
    assert buy.reason_codes == ("INVALID_INITIAL_STOP_SIDE",)

    sell = evaluate_trailing_suggestion(sample(
        direction="SELL", entry=1.1000, current_stop=1.1020,
        initial_stop=1.0990, bid=1.0980, ask=1.0981,
        swing_high=1.0990, swing_low=1.0970))
    assert sell.status == "NO_SUGGESTION"
    assert sell.reason_codes == ("INVALID_INITIAL_STOP_SIDE",)


def test_rejects_current_stop_that_is_looser_than_initial_risk():
    buy = evaluate_trailing_suggestion(sample(
        current_stop=1.0970, initial_stop=1.0980))
    assert buy.status == "NO_SUGGESTION"
    assert buy.reason_codes == ("CURRENT_STOP_LOOSER_THAN_INITIAL",)

    sell = evaluate_trailing_suggestion(sample(
        direction="SELL", entry=1.1000, current_stop=1.1030,
        initial_stop=1.1020, bid=1.0980, ask=1.0981,
        swing_high=1.0990, swing_low=1.0970))
    assert sell.status == "NO_SUGGESTION"
    assert sell.reason_codes == ("CURRENT_STOP_LOOSER_THAN_INITIAL",)
