import pytest

from app.quant_lab.elia98.tick_replay import quotes_from_archive_ticks
from app.quant_lab.elia98.label_contracts import first_executable_entry


def raw_tick(tick_id, event_ts, bid, ask):
    return {
        "tick_id": tick_id, "event_ts_ms": event_ts,
        "bid": bid, "ask": ask,
        "availability_ts_ms": None,
        "availability_status": "UNKNOWN_ARCHIVE_RETRIEVAL_TIME",
    }


def test_archive_ticks_cannot_be_used_without_availability_evidence():
    ticks = [raw_tick("t1", 100, 1.1, 1.1001)]
    with pytest.raises(ValueError, match="HISTORICAL_TICK_AVAILABILITY_UNRESOLVED"):
        quotes_from_archive_ticks(ticks, availability_by_tick_id={})


def test_explicit_availability_map_converts_to_contract_quotes():
    ticks = [raw_tick("t1", 100, 1.1, 1.1001)]
    quotes = quotes_from_archive_ticks(
        ticks, availability_by_tick_id={"t1": 125},
    )
    assert len(quotes) == 1
    assert quotes[0].event_ts_ms == 100
    assert quotes[0].available_ts_ms == 125
    assert quotes[0].bid == 1.1
    assert quotes[0].ask == 1.1001


def test_entry_selection_uses_observed_availability_not_event_order():
    ticks = [
        raw_tick("event_earlier_arrives_later", 110, 1.1, 1.1001),
        raw_tick("event_later_arrives_first", 120, 1.2, 1.2001),
    ]
    quotes = quotes_from_archive_ticks(
        ticks,
        availability_by_tick_id={
            "event_earlier_arrives_later": 180,
            "event_later_arrives_first": 150,
        },
    )
    selected, price, state = first_executable_entry(
        quotes, decision_ms=100, decision_available_ms=130,
        max_wait_ms=100, max_quote_age_ms=100, side="BUY",
    )
    assert state == "ENTRY_SELECTED"
    assert selected.quote_id == "event_later_arrives_first"
    assert price == 1.2001


def test_availability_before_event_time_is_rejected():
    ticks = [raw_tick("t1", 100, 1.1, 1.1001)]
    with pytest.raises(ValueError, match="INVALID_QUOTE_TIMESTAMPS"):
        quotes_from_archive_ticks(ticks, availability_by_tick_id={"t1": 99})



def test_first_touch_uses_bid_for_buy_and_ask_for_sell():
    from app.quant_lab.elia98.tick_replay import first_touch_on_tick_stream
    buy = first_touch_on_tick_stream(
        [{"tick_id": "b1", "event_ts_ms": 200, "bid": 1.101, "ask": 1.1012}],
        side="BUY", entry_ts_ms=100, stop_price=1.09,
        target_price=1.10, end_ts_ms=300,
    )
    sell = first_touch_on_tick_stream(
        [{"tick_id": "s1", "event_ts_ms": 200, "bid": 1.08, "ask": 1.0802}],
        side="SELL", entry_ts_ms=100, stop_price=1.11,
        target_price=1.09, end_ts_ms=300,
    )
    assert buy["outcome"] == "TARGET_TOUCH"
    assert buy["price"] == 1.101
    assert sell["outcome"] == "TARGET_TOUCH"
    assert sell["price"] == 1.0802
    assert buy["estimand"] == "PRICE_TOUCH_NOT_FILL"


def test_first_touch_reports_ambiguous_when_same_timestamp_hits_both_barriers():
    from app.quant_lab.elia98.tick_replay import first_touch_on_tick_stream
    result = first_touch_on_tick_stream(
        [
            {"tick_id": "stop", "event_ts_ms": 200, "bid": 1.08, "ask": 1.0801},
            {"tick_id": "target", "event_ts_ms": 200, "bid": 1.12, "ask": 1.1201},
        ],
        side="BUY", entry_ts_ms=100, stop_price=1.09,
        target_price=1.11, end_ts_ms=300,
    )
    assert result["outcome"] == "AMBIGUOUS_SAME_TIMESTAMP"
    assert set(result["tick_ids"]) == {"stop", "target"}


def test_first_touch_distinguishes_no_observation_from_no_touch():
    from app.quant_lab.elia98.tick_replay import first_touch_on_tick_stream
    common = {"side": "BUY", "entry_ts_ms": 100, "stop_price": 1.09,
              "target_price": 1.11, "end_ts_ms": 300}
    empty = first_touch_on_tick_stream([], **common)
    untouched = first_touch_on_tick_stream(
        [{"tick_id": "quiet", "event_ts_ms": 200, "bid": 1.10, "ask": 1.1001}],
        **common,
    )
    assert empty["outcome"] == "NO_OBSERVATION"
    assert untouched["outcome"] == "NO_TOUCH"


def test_first_touch_rejects_reversed_barrier_geometry():
    from app.quant_lab.elia98.tick_replay import first_touch_on_tick_stream
    with pytest.raises(ValueError, match="BARRIER_ORDER_INVALID"):
        first_touch_on_tick_stream(
            [], side="BUY", entry_ts_ms=100, stop_price=1.12,
            target_price=1.10, end_ts_ms=300,
        )


def test_first_touch_replay_rejects_non_finite_tick_and_barrier_prices():
    from app.quant_lab.elia98.tick_replay import first_touch_on_tick_stream
    with pytest.raises(ValueError, match="INVALID_TICK_PRICE"):
        first_touch_on_tick_stream(
            [{"tick_id": "nan", "event_ts_ms": 2, "bid": float("nan"), "ask": 1.2}],
            side="BUY", entry_ts_ms=1, stop_price=0.9,
            target_price=1.3, end_ts_ms=3,
        )
    with pytest.raises(ValueError, match="INVALID_BARRIER"):
        first_touch_on_tick_stream(
            [], side="BUY", entry_ts_ms=1, stop_price=float("nan"),
            target_price=1.3, end_ts_ms=3,
        )
