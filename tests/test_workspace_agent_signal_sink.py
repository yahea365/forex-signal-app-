import json
import pytest

from workspace_agent.signal_sink import SignalSinkError, trigger_elia_quant_scan


class Response:
    status = 200
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, n=-1): return json.dumps(self.payload).encode("utf-8")


def valid_payload():
    return {
        "status": "WAIT",
        "engine_version": "v4.0",
        "generated_at": "2026-12-17T00:00:00Z",
        "summary": {"signals": 0, "waiting": 3},
        "symbols": {"EURUSD": {"signals": []}},
        "audit": {"scan_saved": 1, "new_signal_events": 0},
        "execution_enabled": False,
    }


def test_signal_sink_posts_only_exact_route_with_service_header():
    seen = []
    def opener(req, timeout):
        seen.append((req.full_url, req.get_method(), req.get_header("X-elia-research-agent"), req.data))
        return Response(valid_payload())
    result = trigger_elia_quant_scan(
        "https://elia-quant.example/api/research-agent/scan",
        "scoped-secret",
        opener=opener,
    )
    assert result["execution_enabled"] is False
    assert result["audit"]["scan_saved"] == 1
    assert seen == [(
        "https://elia-quant.example/api/research-agent/scan",
        "POST",
        "scoped-secret",
        b"{}",
    )]


@pytest.mark.parametrize("url", [
    "http://elia-quant.example/api/research-agent/scan",
    "https://elia-quant.example/api/history",
    "https://elia-quant.example/api/research-agent/scan?admin=true",
    "https://user:pass@elia-quant.example/api/research-agent/scan",
])
def test_signal_sink_rejects_non_exact_or_unsafe_urls(url):
    with pytest.raises(ValueError):
        trigger_elia_quant_scan(url, "secret", opener=lambda *a, **k: Response(valid_payload()))


def test_signal_sink_rejects_any_response_that_claims_execution_enabled():
    payload = valid_payload()
    payload["execution_enabled"] = True
    with pytest.raises(SignalSinkError):
        trigger_elia_quant_scan(
            "https://elia-quant.example/api/research-agent/scan",
            "secret",
            opener=lambda *a, **k: Response(payload),
        )


def test_signal_sink_rejects_missing_scan_contract():
    with pytest.raises(SignalSinkError):
        trigger_elia_quant_scan(
            "https://elia-quant.example/api/research-agent/scan",
            "secret",
            opener=lambda *a, **k: Response({"execution_enabled": False}),
        )
