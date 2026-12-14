import pytest

from app.quant_lab.elia98.label_contracts import (
    HorizonPolicy, LabelInterval, Quote, classify_ohlc_bar,
    executable_exit_price, first_executable_entry, purge_training_samples,
)


def test_horizon_policy_refuses_unfrozen_duration_and_clock():
    policy = HorizonPolicy("SCALP", "M5", "M15", None, None, None, "v1")
    with pytest.raises(ValueError, match="MAX_HOLDING_DURATION_UNRESOLVED"):
        policy.validate()


def test_entry_is_first_valid_quote_strictly_after_decision():
    quotes = [
        Quote(1000, 1000, 1.1, 1.1002, "same-time"),
        Quote(1020, 1300, 1.1010, 1.1012, "earlier-event-but-late-arrival"),
        Quote(1050, 1150, 1.1005, 1.1007, "first-available"),
    ]
    quote, price, status = first_executable_entry(
        quotes, decision_ms=1000, decision_available_ms=1000,
        max_wait_ms=500, max_quote_age_ms=200, side="BUY",
    )
    assert status == "ENTRY_SELECTED"
    assert quote.quote_id == "first-available"
    assert price == 1.1007


def test_entry_missing_returns_no_entry_not_a_fallback_price():
    quote, price, status = first_executable_entry(
        [Quote(1000, 1000, 1.1, 1.1002, "same-time")],
        decision_ms=1000, decision_available_ms=1000,
        max_wait_ms=500, max_quote_age_ms=200, side="SELL",
    )
    assert (quote, price, status) == (None, None, "NO_ENTRY")


def test_buy_sell_use_executable_exit_side():
    quote = Quote(2000, 2000, 1.2, 1.2003, "q")
    assert executable_exit_price(quote, side="BUY") == 1.2
    assert executable_exit_price(quote, side="SELL") == 1.2003


def test_ohlc_dual_barrier_touch_is_ambiguous():
    assert classify_ohlc_bar(
        side="BUY", high=1.12, low=1.08, stop=1.09, target=1.11
    ) == "AMBIGUOUS_PATH"


def test_ohlc_single_barrier_touch_is_classified():
    assert classify_ohlc_bar(
        side="BUY", high=1.10, low=1.08, stop=1.09, target=1.11
    ) == "STOP_ONLY"
    assert classify_ohlc_bar(
        side="SELL", high=1.12, low=1.10, stop=1.11, target=1.09
    ) == "STOP_ONLY"


def test_purge_uses_label_overlap_and_keeps_nonoverlapping_samples():
    samples = [
        LabelInterval("overlap", 0, 10, 11, 30),
        LabelInterval("before", 0, 2, 3, 8),
        LabelInterval("after", 0, 40, 41, 50),
    ]
    kept, purged = purge_training_samples(
        samples, validation_start_ms=20, validation_end_ms=25
    )
    assert [x.sample_id for x in kept] == ["before", "after"]
    assert [x.sample_id for x in purged] == ["overlap"]


def test_invalid_quote_is_rejected():
    with pytest.raises(ValueError, match="INVALID_QUOTE_PAYLOAD"):
        executable_exit_price(
            Quote(10, 10, 1.2, 1.1, "bad"), side="BUY"
        )


def test_entry_rejects_stale_quote_and_late_availability():
    quotes = [
        Quote(1050, 1400, 1.1, 1.1002, "stale"),
        Quote(1100, 1700, 1.1, 1.1002, "late"),
    ]
    quote, price, status = first_executable_entry(
        quotes, decision_ms=1000, decision_available_ms=1000,
        max_wait_ms=500, max_quote_age_ms=200, side="BUY",
    )
    assert (quote, price, status) == (None, None, "NO_ENTRY")


def test_non_finite_quote_prices_are_rejected():
    with pytest.raises(ValueError, match="INVALID_QUOTE_PAYLOAD"):
        executable_exit_price(
            Quote(10, 10, float("nan"), 1.2, "nan-bid"), side="BUY"
        )
    with pytest.raises(ValueError, match="INVALID_QUOTE_PAYLOAD"):
        executable_exit_price(
            Quote(10, 10, 1.2, float("inf"), "inf-ask"), side="SELL"
        )


def test_entry_and_exit_reject_unknown_side():
    with pytest.raises(ValueError, match="INVALID_SIDE"):
        first_executable_entry(
            [], decision_ms=10, decision_available_ms=10,
            max_wait_ms=100, max_quote_age_ms=100, side="HOLD",
        )
    with pytest.raises(ValueError, match="INVALID_SIDE"):
        executable_exit_price(Quote(10, 10, 1.1, 1.2, "q"), side="HOLD")


def test_ohlc_classifier_rejects_non_finite_values_and_invalid_side():
    with pytest.raises(ValueError, match="NON_FINITE_BARRIER_OR_BAR"):
        classify_ohlc_bar(
            side="BUY", high=float("nan"), low=1.0, stop=0.9, target=1.1
        )
    with pytest.raises(ValueError, match="INVALID_SIDE"):
        classify_ohlc_bar(
            side="HOLD", high=1.1, low=1.0, stop=0.9, target=1.2
        )


def test_unknown_horizon_fails_with_contract_error_not_keyerror():
    policy = HorizonPolicy("UNKNOWN", "M5", "M15", 60_000, "WALL_CLOCK", 5_000, "v1")
    with pytest.raises(ValueError, match="UNKNOWN_HORIZON"):
        policy.validate()


def test_horizon_policy_rejects_boolean_duration_values():
    policy = HorizonPolicy("SCALP", "M5", "M15", True, "WALL_CLOCK", 5_000, "v1")
    with pytest.raises(ValueError, match="MAX_HOLDING_DURATION_UNRESOLVED"):
        policy.validate()


def test_quote_rejects_non_numeric_price_payload():
    with pytest.raises(ValueError, match="INVALID_QUOTE_PAYLOAD"):
        executable_exit_price(Quote(10, 10, "1.1", 1.2, "bad-price"), side="BUY")


def test_label_interval_rejects_non_integer_timestamps():
    sample = LabelInterval("fractional", 0, 1.5, 2, 3)
    with pytest.raises(ValueError, match="INVALID_SAMPLE_INTERVAL"):
        sample.validate()


def test_ohlc_classifier_rejects_reversed_barrier_order():
    with pytest.raises(ValueError, match="INVALID_BARRIER_ORDER"):
        classify_ohlc_bar(side="BUY", high=1.2, low=1.0, stop=1.15, target=1.1)
    with pytest.raises(ValueError, match="INVALID_BARRIER_ORDER"):
        classify_ohlc_bar(side="SELL", high=1.2, low=1.0, stop=1.05, target=1.1)


def test_entry_wait_and_quote_age_must_be_positive_integers():
    with pytest.raises(ValueError, match="ENTRY_WAIT_LIMIT_UNRESOLVED"):
        first_executable_entry([], decision_ms=10, decision_available_ms=10,
                               max_wait_ms=True, max_quote_age_ms=100, side="BUY")
    with pytest.raises(ValueError, match="MAX_QUOTE_AGE_UNRESOLVED"):
        first_executable_entry([], decision_ms=10, decision_available_ms=10,
                               max_wait_ms=100, max_quote_age_ms=1.5, side="BUY")
