import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from fastapi.testclient import TestClient
import api_server


client = TestClient(api_server.app)


def setup_function():
    api_server._worker_stop.set()
    worker = api_server._worker_thread
    if worker and worker.is_alive():
        worker.join(timeout=1.0)
    api_server._state.update({
        "active": False, "snapshot": None, "last_scan": None,
        "history": [], "updated_at": None,
    })


def test_research_agent_snapshot_is_read_only_and_filters_news_to_high_impact():
    now = int(time.time() * 1000)
    api_server._state["snapshot"] = {
        "source": "TEST_REAL_FEED",
        "bars": {
            "EURUSD": {"M15": [{"ts": now - 900000, "open": 1.1, "high": 1.11, "low": 1.09, "close": 1.105}]},
            "GBPUSD": {},
            "USDJPY": {"H1": [{"ts": now - 3600000, "open": 155.0, "high": 155.2, "low": 154.9, "close": 155.1}]},
        },
        "news": {"status": "clear", "events": [
            {"currency": "USD", "impact": "HIGH", "name": "CPI"},
            {"currency": "EUR", "impact": "MEDIUM", "name": "PMI"},
            {"currency": "GBP", "impact": "LOW", "name": "Survey"},
        ]},
        "dxy": {"status": "valid", "value": 104.2},
    }
    response = client.get("/api/quant/research-agent/snapshot")
    assert response.status_code == 200
    payload = response.json()
    assert payload["contract_version"] == "elia-workspace-snapshot.v1"
    assert payload["execution_enabled"] is False
    assert payload["snapshot"]["bars"]["USDJPY"]["H1"]
    assert [event["name"] for event in payload["snapshot"]["news"]["events"]] == ["CPI"]
    assert payload["snapshot"]["news"]["filter"] == "HIGH_ONLY"


def test_research_agent_snapshot_reports_wait_for_empty_market_data():
    response = client.get("/api/quant/research-agent/snapshot")
    assert response.status_code == 200
    assert response.json()["state"] == "WAIT"
    assert response.json()["execution_enabled"] is False


def test_research_agent_signal_feed_reads_durable_events_without_triggering_scan(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "events.sqlite3"))
    result = {
        "generated_at_ms": 1700000000000,
        "summary": {"signals": 1, "waiting": 3},
        "symbols": {"EURUSD": {"SCALP": {
            "status": "SIGNAL", "signal_id": "EURUSD:SCALP:BUY:123",
            "side": "BUY", "score": 82, "entry": 1.1,
            "stop_loss": 1.098, "take_profits": [1.102, 1.104],
        }}},
    }
    api_server.record_scan(result, "2026-12-17T10:00:00+00:00")
    response = client.get("/api/quant/research-agent/signals")
    assert response.status_code == 200
    payload = response.json()
    assert payload["contract_version"] == "elia-workspace-signals.v1"
    assert payload["execution_enabled"] is False
    assert payload["signal_lifecycle"]["created"][0]["direction"] == "BUY"
    assert payload["signal_lifecycle"]["created"][0]["take_profits"] == [1.102, 1.104]
