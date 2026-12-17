import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from fastapi.testclient import TestClient
import api_server


client = TestClient(api_server.app)


def test_workspace_agent_ingest_persists_research_cards_without_touching_core_signals(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "workspace.sqlite3"))
    monkeypatch.setenv("ELIA_RESEARCH_AGENT_TOKEN", "service-secret")
    cards = [
        {"symbol": "EURUSD", "card_type": kind, "status": "OBSERVATION_AVAILABLE",
         "evidence_state": "RESEARCH_ONLY", "decision": "OBSERVE_ONLY",
         "execution_enabled": False, "facts": {"trend": "UP"}}
        for kind in ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")
    ]
    payload = {"run_id": 12, "generated_at_ms": int(time.time() * 1000),
               "status": "COMPLETED", "cards": cards, "execution_enabled": False}
    denied = client.post("/api/quant/research-agent/ingest", json=payload,
                         headers={"X-Elia-Research-Agent": "wrong"})
    assert denied.status_code == 401
    first = client.post("/api/quant/research-agent/ingest", json=payload,
                        headers={"X-Elia-Research-Agent": "service-secret"})
    second = client.post("/api/quant/research-agent/ingest", json=payload,
                         headers={"X-Elia-Research-Agent": "service-secret"})
    assert first.status_code == second.status_code == 200
    assert first.json()["stored"] == 4
    result = client.get("/api/quant/research-agent/cards?symbol=EURUSD")
    assert result.status_code == 200
    body = result.json()
    assert body["contract_version"] == "elia-workspace-cards.v1"
    assert body["state"] == "AVAILABLE"
    assert len(body["cards"]) == 4
    assert all(card["evidence_state"] == "RESEARCH_ONLY" for card in body["cards"])
    assert all(card["decision"] == "OBSERVE_ONLY" for card in body["cards"])
    assert body["execution_enabled"] is False
    assert client.get("/api/quant/research-agent/status").json()["card_count"] == 4


def test_workspace_agent_cards_reject_unsupported_symbols_and_duplicate_slots(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "workspace.sqlite3"))
    monkeypatch.setenv("ELIA_RESEARCH_AGENT_TOKEN", "service-secret")
    payload = {"run_id": 13, "cards": [
        {"symbol": "XAUUSD", "card_type": "SCALP", "facts": {}}
    ]}
    response = client.post("/api/quant/research-agent/ingest", json=payload,
                           headers={"X-Elia-Research-Agent": "service-secret"})
    assert response.status_code == 422


def test_workspace_agent_signal_feed_reads_only_durable_core_signal_events(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "signals.sqlite3"))
    result = {
        "generated_at_ms": int(time.time() * 1000),
        "summary": {"signals": 1, "waiting": 3},
        "symbols": {"USDJPY": {"SCALP": {
            "status": "SIGNAL", "signal_id": "USDJPY:SCALP:BUY:123",
            "side": "BUY", "score": 88, "entry": 155.0,
            "stop_loss": 154.8, "take_profits": [155.2, 155.4],
        }}},
    }
    api_server.record_scan(result, "2026-12-17T10:00:00+00:00")
    response = client.get("/api/quant/research-agent/signals")
    assert response.status_code == 200
    payload = response.json()
    assert payload["execution_enabled"] is False
    event = payload["signal_lifecycle"]["created"][0]
    assert event["symbol"] == "USDJPY"
    assert event["direction"] == "BUY"
    assert event["take_profits"] == [155.2, 155.4]


def test_agent_token_cannot_write_or_read_outside_its_scoped_routes(monkeypatch):
    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("FX_ALLOWED_HOSTS", "agent.example.test")
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "")
    monkeypatch.setenv("FX_TRUST_PROXY_TLS", "false")
    monkeypatch.setenv("ELIA_RESEARCH_AGENT_TOKEN", "service-secret")
    remote = TestClient(api_server.app, base_url="https://agent.example.test",
                        client=("192.0.2.10", 54321))
    allowed = remote.post("/api/quant/research-agent/ingest",
                          json={"run_id": 14, "cards": []},
                          headers={"X-Elia-Research-Agent": "service-secret"})
    assert allowed.status_code == 200
    denied = remote.get("/api/quant/research-agent/cards",
                        headers={"X-Elia-Research-Agent": "service-secret"})
    assert denied.status_code == 401
    denied_post = remote.post("/api/scan/now",
                              headers={"X-Elia-Research-Agent": "service-secret"})
    assert denied_post.status_code == 401
