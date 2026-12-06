import pytest

from live_quote_pair_gate_step45 import LivePairThresholds, LiveQuotePairGate

NOW = 1_800_000_000_000


def pair(**left_changes):
    left = {"symbol": "EURUSD", "source": "tiingo_fx", "source_timestamp_utc_ms": NOW-500,
            "received_at_utc_ms": NOW-100, "connected": True, "bid": 1.08000, "ask": 1.08010}
    right = {"symbol": "EURUSD", "source": "broker_b", "source_timestamp_utc_ms": NOW-600,
             "received_at_utc_ms": NOW-120, "connected": True, "bid": 1.08001, "ask": 1.08011}
    left.update(left_changes)
    return [left, right]


def test_healthy_pair_is_swing_and_scalp_eligible_but_never_signal_eligible():
    report = LiveQuotePairGate(symbol="EURUSD").evaluate(pair(), now_utc_ms=NOW)
    assert report["status"] == "HEALTHY"
    assert report["scalp_data_eligible"] is True
    assert report["swing_data_eligible"] is True
    assert report["signal_eligible"] is False
    assert report["independence_verified"] is False


def test_requires_exactly_two_feeds():
    gate = LiveQuotePairGate(symbol="EURUSD")
    assert "EXACTLY_TWO_FEEDS_REQUIRED" in gate.evaluate(pair()[:1], now_utc_ms=NOW)["reasons"]
    assert "EXACTLY_TWO_FEEDS_REQUIRED" in gate.evaluate(pair()+[dict(pair()[1], source="third")], now_utc_ms=NOW)["reasons"]


def test_rejects_duplicate_source_identity():
    values = pair()
    values[1]["source"] = "TIINGO_FX"
    assert "DUPLICATE_SOURCE_ID" in LiveQuotePairGate(symbol="EURUSD").evaluate(values, now_utc_ms=NOW)["reasons"]


def test_rejects_stale_swing_quote():
    values = pair(source_timestamp_utc_ms=NOW-130_000)
    report = LiveQuotePairGate(symbol="EURUSD").evaluate(values, now_utc_ms=NOW)
    assert report["status"] == "WAIT"
    assert "SWING_QUOTE_STALE" in report["reasons"]


def test_swing_can_pass_while_scalp_freshness_fails():
    values = pair(source_timestamp_utc_ms=NOW-10_000)
    values[1]["source_timestamp_utc_ms"] = NOW-10_100
    report = LiveQuotePairGate(symbol="EURUSD").evaluate(values, now_utc_ms=NOW)
    assert report["status"] == "HEALTHY"
    assert report["swing_data_eligible"] is True
    assert report["scalp_data_eligible"] is False
    assert "SCALP_FRESHNESS_NOT_MET" in report["warnings"]


def test_rejects_source_and_receipt_timestamp_skew():
    values = pair(source_timestamp_utc_ms=NOW-5_000)
    values[1]["source_timestamp_utc_ms"] = NOW-1
    values[1]["received_at_utc_ms"] = NOW-1
    values[0]["received_at_utc_ms"] = NOW-5_000
    report = LiveQuotePairGate(symbol="EURUSD").evaluate(values, now_utc_ms=NOW)
    assert "SOURCE_TIMESTAMP_SKEW_TOO_HIGH" in report["reasons"]
    assert "RECEIPT_TIMESTAMP_SKEW_TOO_HIGH" in report["reasons"]


def test_rejects_price_mismatch_and_wide_spread():
    values = pair()
    values[1]["bid"] = 1.08100
    values[1]["ask"] = 1.08110
    report = LiveQuotePairGate(symbol="EURUSD").evaluate(values, now_utc_ms=NOW)
    assert "CROSS_SOURCE_PRICE_MISMATCH" in report["reasons"]
    values = pair()
    values[0]["ask"] = 1.08100
    assert "SPREAD_ABOVE_LIMIT" in LiveQuotePairGate(symbol="EURUSD").evaluate(values, now_utc_ms=NOW)["reasons"]


def test_rejects_disconnect_future_timestamp_and_invalid_symbol():
    values = pair(connected=False)
    assert "SOURCE_DISCONNECTED" in LiveQuotePairGate(symbol="EURUSD").evaluate(values, now_utc_ms=NOW)["reasons"]
    values = pair(source_timestamp_utc_ms=NOW+1)
    assert "SOURCE_TIMESTAMP_IN_FUTURE" in LiveQuotePairGate(symbol="EURUSD").evaluate(values, now_utc_ms=NOW)["reasons"]
    values = pair(symbol="GBPUSD")
    assert "SYMBOL_MISMATCH" in LiveQuotePairGate(symbol="EURUSD").evaluate(values, now_utc_ms=NOW)["reasons"]


def test_validates_configuration_and_clock():
    with pytest.raises(ValueError):
        LivePairThresholds(max_scalp_quote_age_ms=10, max_swing_quote_age_ms=5).validate()
    with pytest.raises(ValueError):
        LiveQuotePairGate(symbol="USDJPY")
    with pytest.raises(ValueError):
        LiveQuotePairGate(symbol="EURUSD").evaluate(pair(), now_utc_ms=True)
