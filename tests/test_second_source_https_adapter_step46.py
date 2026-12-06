import json
from second_source_https_adapter_step46 import SecondSourceHttpsAdapter

class Response:
    status = 200
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self, size): return self.payload[:size]

def test_normalizes_https_quote_without_claiming_identity(monkeypatch):
    monkeypatch.setenv("BROKER_TOKEN", "secret")
    payload = json.dumps({"symbol":"EURUSD", "timestamp_utc_ms":1000, "bid":1.1, "ask":1.1001}).encode()
    adapter = SecondSourceHttpsAdapter(endpoint="https://feed.example/quote", provider_id="broker_b",
        token_env="BROKER_TOKEN", opener=lambda req, timeout: Response(payload), clock_ms=lambda:1100)
    result = adapter.fetch(expected_symbol="EURUSD")
    assert result["accepted"] is True
    assert result["observation"]["received_at_utc_ms"] == 1100
    assert result["independence_verified"] is False

def test_missing_credentials_and_insecure_endpoint_fail_closed(monkeypatch):
    monkeypatch.delenv("MISSING_TOKEN", raising=False)
    adapter = SecondSourceHttpsAdapter(endpoint="https://feed.example", provider_id="broker_b", token_env="MISSING_TOKEN")
    assert adapter.fetch(expected_symbol="GBPUSD")["reason"] == "CREDENTIAL_MISSING"
    import pytest
    with pytest.raises(ValueError): SecondSourceHttpsAdapter(endpoint="http://feed.example", provider_id="broker_b", token_env="TOKEN")
