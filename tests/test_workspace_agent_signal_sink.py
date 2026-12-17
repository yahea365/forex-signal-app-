import json
import time
import pytest

from workspace_agent.signal_sink import SignalSinkError, fetch_elia_quant_signals


class Response:
    status = 200
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, n=-1): return json.dumps(self.payload).encode("utf-8")


def payload():
    return {
        "state": "READY", "updated_at_ms": int(time.time() * 1000),
        "summary": {"signals": 1, "waiting": 8},
        "symbols": {"EURUSD": {"signals": []}},
        "signal_lifecycle": {"created": [{
            "id": "signal-001", "symbol": "EURUSD", "cycle": "SCALP",
            "engine": "SCALP", "direction": "BUY", "entry": 1.08,
            "stop_loss": 1.079, "take_profits": [1.082, 1.084],
            "created_ms": int(time.time() * 1000),
        }]},
        "execution_enabled": False,
    }


def test_signal_reader_uses_exact_authenticated_get_route():
    seen = []
    def opener(req, timeout):
        seen.append((req.full_url, req.get_method(), req.get_header("X-elia-research-agent"), req.data))
        return Response(payload())
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "scoped-secret", opener=opener,
    )
    assert result["execution_enabled"] is False
    assert result["audit"]["new_signal_events"] == 1
    assert result["audit"]["created_signals"][0]["signal_id"] == "signal-001"
    assert result["signal_cards"][0]["signal_id"] == "signal-001"
    assert seen == [(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "GET", "scoped-secret", None,
    )]


@pytest.mark.parametrize("url", [
    "http://elia-quant.example/api/quant/research-agent/signals",
    "https://elia-quant.example/api/quant/signals/latest",
    "https://elia-quant.example/api/quant/research-agent/signals?admin=true",
    "https://user:pass@elia-quant.example/api/quant/research-agent/signals",
])
def test_signal_reader_rejects_non_exact_or_unsafe_urls(url):
    with pytest.raises(ValueError):
        fetch_elia_quant_signals(url, "secret", opener=lambda *a, **k: Response(payload()))


def test_signal_reader_rejects_response_that_claims_execution_enabled():
    data = payload()
    data["execution_enabled"] = True
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals(
            "https://elia-quant.example/api/quant/research-agent/signals",
            "secret", opener=lambda *a, **k: Response(data),
        )


def test_signal_reader_rejects_missing_lifecycle_contract():
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals(
            "https://elia-quant.example/api/quant/research-agent/signals",
            "secret", opener=lambda *a, **k: Response({"execution_enabled": False, "summary": {}}),
        )


def test_signal_reader_drops_stale_or_incomplete_events():
    data = payload()
    data["signal_lifecycle"]["created"][0]["created_ms"] = int(time.time() * 1000) - 600_000
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "secret", opener=lambda *a, **k: Response(data),
    )
    assert result["audit"]["new_signal_events"] == 0
    assert result["signal_cards"] == []


def test_signal_reader_rejects_wrong_side_target_geometry():
    data = payload()
    data["signal_lifecycle"]["created"][0]["take_profits"] = [1.07]
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "secret", opener=lambda *a, **k: Response(data),
    )
    assert result["audit"]["new_signal_events"] == 0
