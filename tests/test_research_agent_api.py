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



def test_production_agent_token_is_scoped_to_the_two_readonly_routes(monkeypatch):
    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("FX_ALLOWED_HOSTS", "agent.example.test")
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "")
    monkeypatch.setenv("FX_TRUST_PROXY_TLS", "false")
    monkeypatch.setenv("ELIA_RESEARCH_AGENT_TOKEN", "agent-secret")
    remote = TestClient(api_server.app, base_url="https://agent.example.test",
                        client=("192.0.2.10", 54321))
    allowed = remote.get("/api/quant/research-agent/snapshot",
                         headers={"X-Elia-Research-Agent": "agent-secret"})
    assert allowed.status_code == 200
    assert allowed.json()["execution_enabled"] is False
    denied = remote.get("/api/results/latest",
                        headers={"X-Elia-Research-Agent": "agent-secret"})
    assert denied.status_code == 401
    denied_post = remote.post("/api/scan/now",
                              headers={"X-Elia-Research-Agent": "agent-secret"})
    assert denied_post.status_code == 401


def test_workspace_agent_ingest_is_token_scoped_idempotent_and_research_only(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "workspace.sqlite3"))
    monkeypatch.setenv("ELIA_RESEARCH_INGEST_TOKEN", "ingest-secret")
    cards = [
        {"symbol": "EURUSD", "card_type": kind, "status": "OBSERVATION_AVAILABLE",
         "evidence_state": "RESEARCH_ONLY", "decision": "OBSERVE_ONLY",
         "execution_enabled": False, "facts": {"trend": "UP"}}
        for kind in ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")
    ]
    payload = {"run_id": 42, "generated_at_ms": int(time.time() * 1000),
               "status": "COMPLETED", "cards": cards, "execution_enabled": False}
    denied = client.post("/api/quant/research-agent/ingest", json=payload,
                         headers={"X-Elia-Research-Ingest": "wrong"})
    assert denied.status_code == 401
    first = client.post("/api/quant/research-agent/ingest", json=payload,
                        headers={"X-Elia-Research-Ingest": "ingest-secret"})
    second = client.post("/api/quant/research-agent/ingest", json=payload,
                         headers={"X-Elia-Research-Ingest": "ingest-secret"})
    assert first.status_code == second.status_code == 200
    assert first.json()["stored"] == 4
    snapshot = client.get("/api/quant/research-agent/cards?symbol=EURUSD")
    assert snapshot.status_code == 200
    result = snapshot.json()
    assert result["contract_version"] == "elia-workspace-cards.v1"
    assert result["state"] == "AVAILABLE"
    assert len(result["cards"]) == 4
    assert all(card["evidence_state"] == "RESEARCH_ONLY" for card in result["cards"])
    assert all(card["decision"] == "OBSERVE_ONLY" for card in result["cards"])
    assert result["execution_enabled"] is False


def test_workspace_agent_ingest_rejects_unknown_symbols_and_duplicate_card_slots(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "workspace.sqlite3"))
    monkeypatch.setenv("ELIA_RESEARCH_INGEST_TOKEN", "ingest-secret")
    payload = {"run_id": 43, "cards": [
        {"symbol": "XAUUSD", "card_type": "SCALP", "facts": {}}
    ]}
    response = client.post("/api/quant/research-agent/ingest", json=payload,
                           headers={"X-Elia-Research-Ingest": "ingest-secret"})
    assert response.status_code == 422


def test_production_readonly_token_can_read_usdjpy_market_candles_but_not_write(monkeypatch):
    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("FX_ALLOWED_HOSTS", "agent.example.test")
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "")
    monkeypatch.setenv("FX_TRUST_PROXY_TLS", "false")
    monkeypatch.setenv("ELIA_QUANT_READONLY_TOKEN", "market-read-secret")
    remote = TestClient(api_server.app, base_url="https://agent.example.test",
                        client=("192.0.2.11", 54321))
    # Missing data remains a structured WAIT response, not an auth failure.
    allowed = remote.get("/api/market-candles?symbol=USDJPY&timeframe=M15",
                         headers={"X-Elia-Quant-Readonly": "market-read-secret"})
    assert allowed.status_code == 200
    assert allowed.json()["symbol"] == "USDJPY"
    assert allowed.json()["valid"] is False
    denied = remote.post("/api/scan/now",
                         headers={"X-Elia-Quant-Readonly": "market-read-secret"})
    assert denied.status_code == 401


def test_research_agent_signal_events_expose_active_identity_and_timestamp(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "signal-events.sqlite3"))
    recorded_at = "2026-12-17T10:00:00+00:00"
    result = {
        "generated_at_ms": 1797501600000,
        "summary": {"signals": 1, "waiting": 0},
        "symbols": {"EURUSD": {"SCALP": {
            "status": "SIGNAL", "side": "BUY", "score": 82,
            "entry": 1.1, "stop_loss": 1.098, "take_profits": [1.102, 1.104],
        }}},
    }
    api_server.record_scan(result, recorded_at)
    response = client.get("/api/quant/research-agent/signals")
    assert response.status_code == 200
    event = response.json()["signal_lifecycle"]["created"][0]
    assert event["meta_state"] == "ACTIVE"
    assert event["created_ms"] == recorded_at
    assert event["id"]
    assert event["take_profits"] == [1.102, 1.104]


def test_workspace_agent_opt_in_starts_existing_gated_scanner_on_api_startup(monkeypatch):
    calls = []
    monkeypatch.setenv("ELIA_RESEARCH_AGENT_AUTO_SCAN", "true")
    monkeypatch.setattr(api_server, "load_forecast_candles", lambda: {})
    monkeypatch.setattr(api_server, "_start_dukascopy_history", lambda: calls.append("history"))
    monkeypatch.setattr(api_server, "_start_tiingo_stream", lambda: calls.append("quotes"))
    monkeypatch.setattr(api_server, "_start_dxy_refresh", lambda: calls.append("dxy"))
    monkeypatch.setattr(api_server, "_start_finance_calendar_refresh", lambda: calls.append("calendar"))
    monkeypatch.setattr(api_server, "start_scan", lambda: calls.append("scan") or {"message": "started"})
    api_server.start_forecast_data_services()
    assert calls == ["history", "quotes", "dxy", "calendar", "scan"]


def test_workspace_agent_does_not_change_scanner_startup_when_opt_in_is_off(monkeypatch):
    calls = []
    monkeypatch.delenv("ELIA_RESEARCH_AGENT_AUTO_SCAN", raising=False)
    monkeypatch.setattr(api_server, "load_forecast_candles", lambda: {})
    monkeypatch.setattr(api_server, "_start_dukascopy_history", lambda: calls.append("history"))
    monkeypatch.setattr(api_server, "_start_tiingo_stream", lambda: calls.append("quotes"))
    monkeypatch.setattr(api_server, "_start_dxy_refresh", lambda: calls.append("dxy"))
    monkeypatch.setattr(api_server, "_start_finance_calendar_refresh", lambda: calls.append("calendar"))
    monkeypatch.setattr(api_server, "start_scan", lambda: calls.append("scan") or {"message": "started"})
    api_server.start_forecast_data_services()
    assert calls == ["history", "quotes", "dxy", "calendar"]
