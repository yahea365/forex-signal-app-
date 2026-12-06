import pytest

from independent_quote_ingress_step44 import IndependentQuoteIngress

NOW = 1_800_000_000_000


def quote(source="broker_b", **overrides):
    value = {
        "symbol": "EURUSD", "source": source,
        "source_timestamp_utc_ms": NOW - 100,
        "received_at_utc_ms": NOW,
        "connected": True, "bid": 1.0800, "ask": 1.0801,
    }
    value.update(overrides)
    return value


def test_accepts_valid_second_source_but_does_not_claim_identity():
    gate = IndependentQuoteIngress(symbol="EURUSD")
    result = gate.add(quote())
    assert result["accepted"] is True
    assert result["provider_identity_verified"] is False
    assert result["independence_verified"] is False
    assert gate.observations()[0]["source"] == "broker_b"


@pytest.mark.parametrize("source", ["tiingo", "Tiingo FX", "tiingo_runtime", "TIINGO-FX-STREAM"])
def test_rejects_tiingo_aliases(source):
    with pytest.raises(ValueError):
        IndependentQuoteIngress(symbol="EURUSD").add(quote(source=source))


def test_rejects_wrong_symbol_invalid_spread_and_nonfinite_price():
    gate = IndependentQuoteIngress(symbol="EURUSD")
    with pytest.raises(ValueError):
        gate.add(quote(symbol="GBPUSD"))
    with pytest.raises(ValueError):
        gate.add(quote(bid=1.2, ask=1.1))
    with pytest.raises(ValueError):
        gate.add(quote(bid=float("nan")))


def test_rejects_bool_timestamps_and_future_source_clock():
    gate = IndependentQuoteIngress(symbol="EURUSD")
    with pytest.raises(ValueError):
        gate.add(quote(source_timestamp_utc_ms=True))
    with pytest.raises(ValueError):
        gate.add(quote(source_timestamp_utc_ms=NOW + 2_000))


def test_requires_strictly_increasing_source_time_and_nonregressing_receipt_time():
    gate = IndependentQuoteIngress(symbol="EURUSD")
    gate.add(quote())
    with pytest.raises(ValueError):
        gate.add(quote(source_timestamp_utc_ms=NOW - 100, received_at_utc_ms=NOW + 1))
    with pytest.raises(ValueError):
        gate.add(quote(source_timestamp_utc_ms=NOW + 10, received_at_utc_ms=NOW - 1))


def test_source_limit_and_remove():
    gate = IndependentQuoteIngress(symbol="EURUSD", max_sources=1)
    gate.add(quote())
    with pytest.raises(ValueError):
        gate.add(quote(source="broker_c"))
    assert gate.remove("broker_b") is True
    assert gate.remove("broker_b") is False
    assert gate.add(quote(source="broker_c"))["accepted"] is True


def test_rejects_invalid_connection_flag_and_bid_ask():
    gate = IndependentQuoteIngress(symbol="EURUSD")
    with pytest.raises(ValueError):
        gate.add(quote(connected=1))
    with pytest.raises(ValueError):
        gate.add(quote(ask=0))


def test_symbol_and_source_constructor_validation():
    with pytest.raises(ValueError):
        IndependentQuoteIngress(symbol="USDJPY")
    with pytest.raises(ValueError):
        IndependentQuoteIngress(symbol="EURUSD", max_sources=0)
