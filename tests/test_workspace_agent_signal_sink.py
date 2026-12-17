import json
from datetime import datetime, timezone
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
        "contract_version": "elia-workspace-signals.v1",
        "state": "AVAILABLE",
        "updated_at_ms": now,
        "summary": {"signals": 1, "waiting": 11},
        "signal_lifecycle": {"created": [{
            "id": "v4:usdjpy-scalp-001", "symbol": "USDJPY",
            "engine": "SCALP", "cycle": "SCALP", "direction": "BUY",
            "entry": 155.0, "stop_loss": 154.8, "take_profits": [155.2, 155.4],
            "score": 88, "created_ms": now - 60_000, "meta_state": "ACTIVE",
        }]},
        "source": "ELIA_QUANT_DURABLE_SIGNAL_AUDIT",
        "execution_enabled": False,
    }


def test_signal_reader_uses_service_only_readonly_get_route_and_returns_fresh_signal():
    seen = []
    def opener(req, timeout):
        seen.append((req.full_url, req.get_method(),
                     req.get_header("X-elia-research-agent"), req.data))
        return Response(payload())
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "scoped-secret", opener=opener,
    )
    assert result["execution_enabled"] is False
    assert result["summary"]["signals"] == 1
    assert result["audit"]["new_signal_events"] == 1
    assert result["signal_cards"][0]["signal_id"] == "v4:usdjpy-scalp-001"
    assert result["signal_cards"][0]["horizon"] == "SCALP"
    assert seen == [(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "GET", "scoped-secret", None,
    )]


@pytest.mark.parametrize("url", [
    "http://elia-quant.example/api/quant/research-agent/signals",
    "https://elia-quant.example/api/research-agent/scan",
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


def test_signal_reader_rejects_missing_durable_event_contract():
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals(
            "https://elia-quant.example/api/quant/research-agent/signals",
            "secret", opener=lambda *a, **k: Response({"execution_enabled": False, "summary": {}}),
        )


def test_signal_reader_drops_stale_watchlist_and_bad_geometry_events():
    data = payload()
    base = data["signal_lifecycle"]["created"][0]
    data["signal_lifecycle"]["created"].extend([
        {**base, "id": "stale", "created_ms": int(time.time() * 1000) - 600_000},
        {**base, "id": "watch", "meta_state": "WATCHLIST"},
        {**base, "id": "bad-geometry", "take_profits": [154.9]},
        {**base, "id": "missing-time", "created_ms": None},
    ])
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "secret", opener=lambda *a, **k: Response(data),
    )
    assert len(result["signal_cards"]) == 1
    assert result["signal_cards"][0]["signal_id"] == "v4:usdjpy-scalp-001"


def test_signal_reader_accepts_iso_timestamp_and_sell_geometry():
    data = payload()
    now = datetime.now(timezone.utc).isoformat()
    data["signal_lifecycle"]["created"] = [{
        "id": "eur-sell", "symbol": "EURUSD", "direction": "SELL",
        "entry": 1.1, "stop_loss": 1.101, "take_profits": [1.099, 1.098],
        "recorded_at": now, "meta_state": "ACTIVE",
    }]
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "secret", opener=lambda *a, **k: Response(data),
    )
    assert result["signal_cards"][0]["signal_id"] == "eur-sell"
    assert result["signal_cards"][0]["direction"] == "SELL"
