import json
import time
import pytest

from workspace_agent.signal_sink import SignalSinkError, fetch_elia_quant_signals


class Response:
    status = 200
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, n=-1):
        return json.dumps(self.payload).encode("utf-8")


def payload():
    now = int(time.time() * 1000)
    return {
        "generated_at_ms": now,
        "strategy_version": "signal-engine-v4.0",
        "source": "ELIA QUANT V4 + Meta-Controller",
        "summary": {"signals": 1, "waiting": 11},
        "signal_cards": [{
            "symbol": "USDJPY", "horizon": "SCALP", "direction": "BUY",
            "entry": 155.0, "stop_loss": 154.8, "take_profits": [155.2, 155.4],
            "score": 88, "signal_id": "v4:usdjpy-scalp-001",
            "meta_state": "ACTIVE", "execution_enabled": False,
        }],
        "audit": {"new_signal_events": 1},
        "ui_result": {"status": "SIGNALS"},
        "execution_enabled": False,
    }


def test_signal_reader_uses_scoped_post_route_and_returns_active_signal_card():
    seen = []
    def opener(req, timeout):
        seen.append((req.full_url, req.get_method(),
                     req.get_header("X-elia-research-agent"), req.data))
        return Response(payload())
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/research-agent/scan",
        "scoped-secret", opener=opener,
    )
    assert result["execution_enabled"] is False
    assert result["summary"]["signals"] == 1
    assert result["audit"]["new_signal_events"] == 1
    assert result["signal_cards"][0]["signal_id"] == "v4:usdjpy-scalp-001"
    assert result["signal_cards"][0]["horizon"] == "SCALP"
    assert seen == [(
        "https://elia-quant.example/api/research-agent/scan",
        "POST", "scoped-secret", b"",
    )]


@pytest.mark.parametrize("url", [
    "http://elia-quant.example/api/research-agent/scan",
    "https://elia-quant.example/api/quant/research-agent/signals",
    "https://elia-quant.example/api/research-agent/scan?admin=true",
    "https://user:pass@elia-quant.example/api/research-agent/scan",
])
def test_signal_reader_rejects_non_exact_or_unsafe_urls(url):
    with pytest.raises(ValueError):
        fetch_elia_quant_signals(url, "secret", opener=lambda *a, **k: Response(payload()))


def test_signal_reader_rejects_response_that_claims_execution_enabled():
    data = payload()
    data["execution_enabled"] = True
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals(
            "https://elia-quant.example/api/research-agent/scan",
            "secret", opener=lambda *a, **k: Response(data),
        )


def test_signal_reader_rejects_missing_signal_card_contract():
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals(
            "https://elia-quant.example/api/research-agent/scan",
            "secret", opener=lambda *a, **k: Response({"execution_enabled": False, "summary": {}}),
        )


def test_signal_reader_drops_non_active_and_bad_price_geometry_cards():
    data = payload()
    data["signal_cards"].append({
        **data["signal_cards"][0], "signal_id": "watch-only", "meta_state": "WATCHLIST"
    })
    data["signal_cards"].append({
        **data["signal_cards"][0], "signal_id": "bad-geometry", "take_profits": [154.9]
    })
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/research-agent/scan",
        "secret", opener=lambda *a, **k: Response(data),
    )
    assert len(result["signal_cards"]) == 1
    assert result["signal_cards"][0]["signal_id"] == "v4:usdjpy-scalp-001"


def test_signal_reader_rejects_stale_or_future_scan_result():
    data = payload()
    data["generated_at_ms"] = int(time.time() * 1000) - 600_000
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals(
            "https://elia-quant.example/api/research-agent/scan",
            "secret", opener=lambda *a, **k: Response(data),
        )
    data["generated_at_ms"] = int(time.time() * 1000) + 600_000
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals(
            "https://elia-quant.example/api/research-agent/scan",
            "secret", opener=lambda *a, **k: Response(data),
        )
