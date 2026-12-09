from app.forward_looking_suite_v1 import build_forward_looking_suite


def test_suite_exposes_eight_distinct_cores_and_never_executes():
    result = build_forward_looking_suite({"bars": {}, "quotes": {}, "dxy": {}, "news": {}}, now_ms=1_800_000_000_000)
    assert result["version"] == "elia-forward-suite-v1.0"
    assert result["execution_enabled"] is False
    for symbol in ("EURUSD", "GBPUSD"):
        cores = result["symbols"][symbol]["cores"]
        assert [core["id"] for core in cores] == list(range(1, 9))
        assert result["symbols"][symbol]["decision_policy"]["final_signal_override"] is False
        assert result["symbols"][symbol]["decision_policy"]["execution_enabled"] is False


def test_suite_fails_closed_for_missing_market_data():
    result = build_forward_looking_suite(None, now_ms=1_800_000_000_000)
    assert result["state"] == "WAIT"
    assert result["symbols"] == {}
    assert result["execution_enabled"] is False


def test_incomplete_candles_are_not_used_as_complete_bars():
    snapshot = {"bars": {"EURUSD": {"M15": [
        {"ts": 1_799_999_000_000, "open": 1.1, "high": 1.2, "low": 1.0, "close": 1.15, "complete": False}
    ]}}, "dxy": {}, "news": {}}
    result = build_forward_looking_suite(snapshot, now_ms=1_800_000_000_000)
    quality = result["symbols"]["EURUSD"]["data_quality"]["M15"]
    assert quality["state"] == "PARTIAL"
    assert quality["count"] == 0
