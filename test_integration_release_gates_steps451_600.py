import pytest
from integration_release_gates_steps451_600 import *

NOW=1800000000000
def quote(ts=NOW):
    return {"symbol":"EURUSD","timeframe":"M5","timestamp":ts,"bid":1.1,"ask":1.1002,"provider_request_id":"r1"}

def test_lifecycle_happy_and_invalid():
    assert provider_lifecycle("STOPPED","start")["state"]=="CONNECTING"
    assert not provider_lifecycle("STOPPED","connected")["accepted"]
def test_lifecycle_fail_closed():
    assert provider_lifecycle("READY","failure")["state"]=="DEGRADED"
    assert provider_lifecycle("READY","stop")["orders_sent"]==0
def test_quote_cache_valid(): assert validate_quote_cache(quote(),now_ms=NOW)["usable"]
def test_quote_cache_stale(): assert "stale_entry" in validate_quote_cache(quote(NOW-200000),now_ms=NOW)["errors"]
def test_quote_cache_crossed(): assert "crossed_market" in validate_quote_cache({**quote(),"ask":1.0},now_ms=NOW)["errors"]
def test_quote_cache_bad_time(): assert not validate_quote_cache({**quote(),"timestamp":"2026-01-01"},now_ms=NOW)["usable"]
def test_fingerprint_stable(): assert cache_fingerprint(quote())==cache_fingerprint(dict(quote()))
def test_cache_replay_blocked():
    c=QuoteCache(); assert c.put(quote(),now_ms=NOW)["accepted"]
    assert not c.put(quote(),now_ms=NOW)["accepted"]
def test_cache_out_of_order_blocked():
    c=QuoteCache(); c.put(quote(),now_ms=NOW)
    assert not c.put(quote(NOW-1),now_ms=NOW)["accepted"]
def test_cache_miss(): assert QuoteCache().get("EURUSD","M5",now_ms=NOW)["status"]=="MISS"
def test_cache_capacity_bound():
    c=QuoteCache(1); c.put(quote(),now_ms=NOW)
    q={**quote(),"symbol":"GBPUSD","timestamp":NOW+1}
    c.put(q,now_ms=NOW+1); assert c.get("EURUSD","M5",now_ms=NOW+1)["status"]=="MISS"
def test_secret_readiness_does_not_expose():
    r=secret_readiness({"TIINGO_API_TOKEN":"supersecret"}); assert r["status"]=="READY" and "supersecret" not in str(r)
def test_secret_policy_rejects_bad():
    assert not validate_secret_policy("UNKNOWN","supersecret")["valid"]
def test_provider_readiness_fail_closed():
    assert provider_readiness({"state":"READY","authenticated":True},{"status":"MISSING"})["status"]=="WAIT"
def test_provider_readiness_requires_auth():
    assert provider_readiness({"state":"READY","authenticated":False},{"status":"READY"})["status"]=="WAIT"
def test_health_freshness():
    assert health_report(api_ok=True,provider_ok=True,cache_ok=True,last_data_timestamp=NOW,now_ms=NOW)["readiness"]=="READY"
def test_health_stale():
    assert health_report(api_ok=True,provider_ok=True,cache_ok=True,last_data_timestamp=NOW-200000,now_ms=NOW)["readiness"]=="WAIT"
def test_mobile_gate_blocked_by_missing_device():
    r=mobile_release_gate(api_contract_tests=True,secure_transport=True,auth_enabled=True,push_tested=True,android_device_tested=False,provider_verified=True)
    assert r["status"]=="BLOCKED" and not r["apk_release_allowed"]
def test_mobile_gate_never_authorizes_deployment():
    r=mobile_release_gate(api_contract_tests=True,secure_transport=True,auth_enabled=True,push_tested=True,android_device_tested=True,provider_verified=True)
    assert r["status"]=="PASS" and not r["deployment_allowed"]
def test_scan_policy():
    assert scan_request_policy(enabled=True,interval_seconds=60)["accepted"]
    assert not scan_request_policy(enabled=True,interval_seconds=1)["accepted"]
def test_sanitize_nested_secrets():
    r=sanitize_diagnostic({"api_key":"abc","nested":{"Authorization":"Bearer abc"}})
    assert "abc" not in str(r)
def test_snapshot_audit_rejects_orders():
    r=audit_snapshot({"symbol":"EURUSD","execution_enabled":True,"orders_sent":1,"status":"READY","timestamp":NOW},expected_symbol="EURUSD",now_ms=NOW)
    assert r["status"]=="REJECT"
def test_aggregate_readiness():
    assert aggregate_readiness([{"status":"PASS"},{"status":"WAIT"}])["status"]=="WAIT"
