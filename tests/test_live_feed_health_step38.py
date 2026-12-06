import pytest
from live_feed_health_step38 import LiveFeedHealthMonitor, FeedHealthThresholds

NOW = 1_800_000_000_000

def pair(ts=NOW, received=NOW, connected=True, bid1=1.10000, ask1=1.10010,
         bid2=1.10001, ask2=1.10011):
    return [
        {"symbol":"EURUSD","source":"broker","source_timestamp_utc_ms":ts,
         "received_at_utc_ms":received,"connected":connected,"bid":bid1,"ask":ask1},
        {"symbol":"EURUSD","source":"reference","source_timestamp_utc_ms":ts,
         "received_at_utc_ms":received,"connected":connected,"bid":bid2,"ask":ask2},
    ]

def test_healthy_pair_is_not_signal_permission():
    r=LiveFeedHealthMonitor().evaluate(pair(), now_utc_ms=NOW)
    assert r["status"] == "HEALTHY"
    assert r["symbols"]["EURUSD"]["scalp_data_eligible"]
    assert r["signal_eligible"] is False
    assert r["execution_enabled"] is False
    assert r["is_live"] is False

def test_missing_independent_source_waits():
    r=LiveFeedHealthMonitor().evaluate(pair()[:1], now_utc_ms=NOW)
    assert r["status"] == "WAIT"
    assert "INDEPENDENT_SOURCE_PAIR_REQUIRED" in r["symbols"]["EURUSD"]["reasons"]

def test_disconnected_feed_waits():
    r=LiveFeedHealthMonitor().evaluate(pair(connected=False), now_utc_ms=NOW)
    assert r["status"] == "WAIT"

def test_stale_source_waits():
    r=LiveFeedHealthMonitor().evaluate(pair(ts=NOW-130_000), now_utc_ms=NOW)
    assert "SOURCE_QUOTE_STALE" in r["feeds"]["EURUSD:broker"]["reasons"]

def test_receipt_silence_waits():
    r=LiveFeedHealthMonitor().evaluate(pair(received=NOW-11_000), now_utc_ms=NOW)
    assert "RECEIPT_SILENCE_TIMEOUT" in r["feeds"]["EURUSD:broker"]["reasons"]

def test_slight_source_future_is_warning_but_not_swing_stale():
    r=LiveFeedHealthMonitor().evaluate(pair(ts=NOW+500), now_utc_ms=NOW)
    assert "SOURCE_CLOCK_SLIGHTLY_AHEAD" in r["feeds"]["EURUSD:broker"]["warnings"]

def test_large_future_timestamp_waits():
    r=LiveFeedHealthMonitor().evaluate(pair(ts=NOW+2_000), now_utc_ms=NOW)
    assert r["status"] == "WAIT"

def test_cross_source_mismatch_waits():
    r=LiveFeedHealthMonitor().evaluate(pair(bid2=1.1010, ask2=1.1011), now_utc_ms=NOW)
    assert "CROSS_SOURCE_PRICE_MISMATCH" in r["symbols"]["EURUSD"]["reasons"]

def test_single_tick_jump_waits():
    m=LiveFeedHealthMonitor()
    m.evaluate(pair(), now_utc_ms=NOW)
    r=m.evaluate(pair(ts=NOW+1_000, received=NOW+1_000, bid1=1.1030, ask1=1.1031,
                      bid2=1.10301, ask2=1.10311), now_utc_ms=NOW+1_000)
    assert "ABNORMAL_SINGLE_TICK_JUMP" in r["feeds"]["EURUSD:broker"]["reasons"]

def test_timestamp_regression_waits():
    m=LiveFeedHealthMonitor()
    m.evaluate(pair(), now_utc_ms=NOW)
    r=m.evaluate(pair(ts=NOW-1, received=NOW+1), now_utc_ms=NOW+1)
    assert "SOURCE_TIMESTAMP_REGRESSION" in r["feeds"]["EURUSD:broker"]["reasons"]

def test_recovery_requires_consecutive_quotes():
    m=LiveFeedHealthMonitor()
    m.evaluate(pair(connected=False), now_utc_ms=NOW)
    for i in range(1, 3):
        r=m.evaluate(pair(ts=NOW+i*1000, received=NOW+i*1000), now_utc_ms=NOW+i*1000)
        assert r["feeds"]["EURUSD:broker"]["status"] == "WAIT"
        assert "RECOVERY_WARMUP" in r["feeds"]["EURUSD:broker"]["warnings"]
    r=m.evaluate(pair(ts=NOW+3000, received=NOW+3000), now_utc_ms=NOW+3000)
    assert r["feeds"]["EURUSD:broker"]["status"] == "HEALTHY"

def test_scalp_and_swing_freshness_are_separate():
    r=LiveFeedHealthMonitor().evaluate(pair(ts=NOW-20_000, received=NOW), now_utc_ms=NOW)
    s=r["symbols"]["EURUSD"]
    assert not s["scalp_data_eligible"]
    assert s["swing_data_eligible"]

def test_invalid_bid_ask_waits():
    obs=pair()
    obs[0]["ask"]=obs[0]["bid"]-0.0001
    r=LiveFeedHealthMonitor().evaluate(obs, now_utc_ms=NOW)
    assert "INVALID_BID_ASK" in r["feeds"]["EURUSD:broker"]["reasons"]

def test_duplicate_feed_rejected():
    with pytest.raises(ValueError):
        LiveFeedHealthMonitor().evaluate(pair()+[pair()[0]], now_utc_ms=NOW)

def test_invalid_clock_rejected():
    with pytest.raises(ValueError):
        LiveFeedHealthMonitor().evaluate(pair(), now_utc_ms=True)

def test_invalid_thresholds_rejected():
    with pytest.raises(ValueError):
        FeedHealthThresholds(recovery_quotes_required=0).validate()
