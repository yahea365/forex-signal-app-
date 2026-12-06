import time
import pytest
from integration_runtime_steps601_640 import IntegrationRuntime

def quote(ts, bid=1.1, ask=1.1001, source="fixture"):
    return {"bid": bid, "ask": ask, "ts": ts, "source": source}

def snapshot(ts):
    return {"quotes": {"EURUSD": quote(ts), "GBPUSD": quote(ts, 1.27, 1.2701)},
            "dxy": {"trend": "UNKNOWN"}, "news": {"status": "unknown"}, "bars": {}}

def test_empty_runtime_is_wait_and_fail_closed():
    result = IntegrationRuntime().status(env={})
    assert result["status"] == "WAIT"
    assert result["execution_enabled"] is False
    assert result["deployment_allowed"] is False
    assert result["orders_sent"] == 0

def test_valid_quotes_ingest_both_symbols():
    now = int(time.time() * 1000)
    result = IntegrationRuntime().ingest_snapshot(snapshot(now), now_ms=now)
    assert result["accepted"] is True
    assert result["accepted_symbols"] == ["EURUSD", "GBPUSD"]

def test_missing_quotes_object_rejected():
    assert not IntegrationRuntime().ingest_snapshot({"quotes": []})["accepted"]

def test_missing_symbol_is_reported():
    now = int(time.time() * 1000)
    s = snapshot(now); del s["quotes"]["GBPUSD"]
    result = IntegrationRuntime().ingest_snapshot(s, now_ms=now)
    assert result["accepted_symbols"] == ["EURUSD"]
    assert "GBPUSD" in result["rejected"]

def test_invalid_quote_shape_rejected():
    now = int(time.time() * 1000)
    s = snapshot(now); s["quotes"]["EURUSD"] = []
    result = IntegrationRuntime().ingest_snapshot(s, now_ms=now)
    assert "EURUSD" in result["rejected"]

def test_stale_quote_rejected():
    now = int(time.time() * 1000)
    result = IntegrationRuntime().ingest_snapshot(snapshot(now-200_000), now_ms=now)
    assert result["accepted"] is False

def test_future_quote_rejected():
    now = int(time.time() * 1000)
    result = IntegrationRuntime().ingest_snapshot(snapshot(now+60_000), now_ms=now)
    assert result["accepted"] is False

def test_crossed_market_rejected():
    now = int(time.time() * 1000)
    s = snapshot(now); s["quotes"]["EURUSD"] = quote(now, 1.2, 1.1)
    result = IntegrationRuntime().ingest_snapshot(s, now_ms=now)
    assert "EURUSD" in result["rejected"]

def test_missing_source_rejected():
    now = int(time.time() * 1000)
    s = snapshot(now); s["quotes"]["EURUSD"]["source"] = ""
    result = IntegrationRuntime().ingest_snapshot(s, now_ms=now)
    assert "source_missing" in result["rejected"]["EURUSD"]

def test_duplicate_timestamp_replay_rejected():
    now = int(time.time() * 1000)
    rt = IntegrationRuntime()
    assert rt.ingest_snapshot(snapshot(now), now_ms=now)["accepted"]
    result = rt.ingest_snapshot(snapshot(now), now_ms=now)
    assert result["accepted"] is False
    assert "replay_or_out_of_order" in result["rejected"]["EURUSD"]

def test_out_of_order_timestamp_rejected():
    now = int(time.time() * 1000)
    rt = IntegrationRuntime()
    rt.ingest_snapshot(snapshot(now), now_ms=now)
    result = rt.ingest_snapshot(snapshot(now-1000), now_ms=now)
    assert result["accepted"] is False

def test_provider_unknown_is_not_ready():
    rt = IntegrationRuntime()
    assert rt.status(env={"TIINGO_API_TOKEN":"not-a-real-token"})["status"] == "WAIT"

def test_provider_ready_requires_authentication_flag():
    rt = IntegrationRuntime()
    rt.set_provider_state("tiingo", state="READY", authenticated=False)
    assert rt.status(env={"TIINGO_API_TOKEN":"not-a-real-token"})["status"] == "WAIT"

def test_provider_state_allowlist():
    rt = IntegrationRuntime()
    assert rt.set_provider_state("evil", state="READY") is False
    assert rt.set_provider_state("tiingo", state="COMPROMISED") is False

def test_authenticated_provider_still_needs_snapshot():
    rt = IntegrationRuntime()
    rt.set_provider_state("tiingo", state="READY", authenticated=True)
    assert rt.status(env={"TIINGO_API_TOKEN":"placeholder-secret"})["status"] == "WAIT"

def test_secret_values_never_returned():
    secret = "very-private-placeholder"
    rt = IntegrationRuntime()
    result = rt.status(env={"TIINGO_API_TOKEN":secret})
    assert secret not in str(result)
    assert result["secrets"]["values_exposed"] is False

def test_diagnostics_do_not_include_raw_credentials():
    now = int(time.time()*1000)
    rt = IntegrationRuntime()
    rt.ingest_snapshot(snapshot(now), now_ms=now)
    result = rt.status(env={"TIINGO_API_TOKEN":"super-secret"})
    assert "super-secret" not in str(result)

def test_execution_invariants_always_present():
    now = int(time.time()*1000)
    result = IntegrationRuntime().ingest_snapshot(snapshot(now), now_ms=now)
    assert result["execution_enabled"] is False
    assert result["orders_sent"] == 0

def test_provider_state_snapshot_is_copy():
    rt = IntegrationRuntime()
    rt.set_provider_state("tiingo", state="READY", authenticated=True)
    status = rt.status(env={})
    status["providers"]["tiingo"]["state"] = "BROKEN"
    assert rt.status(env={})["providers"]["tiingo"]["state"] == "READY"

def test_non_mapping_snapshot_fails_closed():
    assert IntegrationRuntime().ingest_snapshot(None)["accepted"] is False
