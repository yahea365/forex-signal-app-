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
