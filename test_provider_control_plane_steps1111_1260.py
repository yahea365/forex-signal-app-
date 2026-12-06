import pytest
from provider_control_plane_steps1111_1260 import (
    ProviderControlPlane, secret_inventory, redact_mapping,
    validate_provider_observation, build_provider_readiness,
)


def test_secret_inventory_never_exposes_values():
    report = secret_inventory({"TIINGO_API_TOKEN": "topsecret", "REALMARKETAPI_KEY": "abc"})
    assert report["configured_count"] == 2
    assert "topsecret" not in repr(report) and "abc" not in repr(report)
    assert report["values_exposed"] is False

@pytest.mark.parametrize("name", ["tiingo", "dxy", "news"])
def test_provider_secret_presence(name):
    key = {"tiingo": "TIINGO_API_TOKEN", "dxy": "REALMARKETAPI_KEY", "news": "FINANCE_CALENDAR_API_KEY"}[name]
    assert secret_inventory({key: "x"})["providers"][name]["configured"] is True

@pytest.mark.parametrize("bad", [None, "", "  ", 123, False])
def test_empty_or_invalid_secret_is_not_configured(bad):
    assert secret_inventory({"TIINGO_API_TOKEN": bad})["providers"]["tiingo"]["configured"] is False

@pytest.mark.parametrize("key", ["api_key", "TOKEN", "client_secret", "password", "Authorization"])
def test_recursive_redaction(key):
    result = redact_mapping({"nested": [{key: "do-not-leak"}]})
    assert "do-not-leak" not in repr(result)

@pytest.mark.parametrize("value", ["Bearer abc.def", "api_key=xyz", "token: secretvalue"])
def test_free_text_redaction(value):
    assert "abc.def" not in repr(redact_mapping(value))
    assert "xyz" not in repr(redact_mapping(value))
    assert "secretvalue" not in repr(redact_mapping(value))

@pytest.mark.parametrize("kwargs", [
    {"failure_threshold": 0}, {"failure_threshold": 21}, {"cooldown_ms": 999},
    {"cooldown_ms": 3_600_001}, {"max_requests_per_minute": 0},
    {"max_requests_per_minute": 601},
])
def test_policy_bounds(kwargs):
    with pytest.raises(ValueError): ProviderControlPlane(**kwargs)

@pytest.mark.parametrize("provider,state", [("unknown", "STOPPED"), ("tiingo", "UNKNOWN")])
def test_invalid_transition(provider, state):
    assert not ProviderControlPlane().transition(provider, state)["accepted"]

def test_ready_cannot_be_forged_by_transition():
    result = ProviderControlPlane().transition("tiingo", "READY")
    assert result["accepted"] is False
    assert result["reason"] == "verified_health_evidence_required"

def test_authenticated_flag_cannot_be_forged():
    assert not ProviderControlPlane().transition("tiingo", "CONNECTING", authenticated=True)["accepted"]

def test_unconfigured_provider_cannot_be_configured_state():
    assert ProviderControlPlane().transition("tiingo", "CONFIGURED")["accepted"] is False

def test_configured_provider_starts_configured_not_authenticated():
    cp = ProviderControlPlane(env={"TIINGO_API_TOKEN": "x"})
    item = cp.status()["providers"]["tiingo"]
    assert item["state"] == "CONFIGURED" and item["authenticated"] is False

def test_failure_threshold_opens_circuit():
    cp = ProviderControlPlane(failure_threshold=2, cooldown_ms=5000)
    cp.record_failure("tiingo", now_ms=1000)
    result = cp.record_failure("tiingo", now_ms=2000)
    assert result["state"] == "OPEN_CIRCUIT" and result["retry_after_ms"] == 5000

def test_open_circuit_blocks_requests_until_cooldown():
    cp = ProviderControlPlane(failure_threshold=1, cooldown_ms=5000)
    cp.record_failure("dxy", now_ms=1000)
    assert cp.allow_request("dxy", now_ms=2000)["reason"] == "circuit_open"
    assert cp.allow_request("dxy", now_ms=7000)["reason"] == "half_open_probe_not_implemented"

def test_success_does_not_close_open_circuit():
    cp = ProviderControlPlane(failure_threshold=1)
    cp.record_failure("news", now_ms=1000)
    result = cp.record_success("news", now_ms=2000)
    assert result["accepted"] is False
    assert cp.status(now_ms=2000)["providers"]["news"]["state"] == "OPEN_CIRCUIT"

def test_success_is_telemetry_not_ready():
    cp = ProviderControlPlane()
    result = cp.record_success("tiingo", now_ms=1234, evidence_id="local-test")
    assert result["accepted"] is True and result["state"] == "DEGRADED"
    assert cp.status(now_ms=1234)["providers"]["tiingo"]["authenticated"] is False

def test_rate_limit_and_window_expiry():
    cp = ProviderControlPlane(max_requests_per_minute=2)
    assert cp.allow_request("tiingo", now_ms=1000)["allowed"]
    assert cp.allow_request("tiingo", now_ms=1001)["allowed"]
    assert cp.allow_request("tiingo", now_ms=1002)["reason"] == "rate_limited"
    assert cp.allow_request("tiingo", now_ms=61001)["allowed"]

def test_unknown_provider_request_denied():
    assert not ProviderControlPlane().allow_request("other")["allowed"]

@pytest.mark.parametrize("observation", [None, [], "bad", {"symbol": "USDJPY"}])
def test_bad_observations_rejected(observation):
    assert validate_provider_observation(observation, now_ms=1000)["valid"] is False

def test_valid_observation_is_not_authenticated():
    obs = {"symbol":"EURUSD", "source":"provider-a", "timestamp_utc_ms":990, "bid":1.1, "ask":1.1001}
    result = validate_provider_observation(obs, now_ms=1000)
    assert result["valid"] and result["identity_authenticated"] is False

def test_boolean_timestamp_and_prices_rejected():
    base = {"symbol":"EURUSD", "source":"a", "timestamp_utc_ms":True, "bid":True, "ask":1.1}
    result = validate_provider_observation(base, now_ms=1000)
    assert not result["valid"]
    assert "timestamp_not_integer" in result["errors"] and "bid_invalid" in result["errors"]

@pytest.mark.parametrize("ts,expected", [(1001,"timestamp_in_future"), (0,"stale_observation")])
def test_time_bounds(ts, expected):
    obs = {"symbol":"GBPUSD", "source":"a", "timestamp_utc_ms":ts, "bid":1.2, "ask":1.2002}
    clock = 1000 if ts == 1001 else 40000
    assert expected in validate_provider_observation(obs, now_ms=clock)["errors"]

def test_crossed_market_rejected():
    obs = {"symbol":"EURUSD", "source":"a", "timestamp_utc_ms":1000, "bid":1.2, "ask":1.1}
    assert "crossed_market" in validate_provider_observation(obs, now_ms=40000)["errors"]

def test_readiness_always_wait_without_verified_all_sources():
    result = build_provider_readiness({"providers": {"tiingo":{"state":"READY","authenticated":True}}})
    assert result["status"] == "WAIT"

def test_status_is_fail_closed_and_network_free():
    result = ProviderControlPlane().status(now_ms=1000)
    assert result["status"] == "WAIT" and result["network_calls_performed"] == 0
    assert result["execution_enabled"] is False and result["deployment_allowed"] is False
    assert result["orders_sent"] == 0

def test_event_log_is_bounded():
    cp = ProviderControlPlane()
    for i in range(250): cp.record_failure("tiingo", now_ms=i, error_code="x")
    status = cp.status(now_ms=300)
    assert status["event_count"] == 200 and len(status["events"]) == 30

@pytest.mark.parametrize("bad", [True, -1, 1.5, "1"])
def test_invalid_clock_rejected(bad):
    with pytest.raises(ValueError): ProviderControlPlane().status(now_ms=bad)
