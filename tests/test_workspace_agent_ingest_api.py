import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from fastapi.testclient import TestClient
import api_server
from workspace_agent_store import get_workspace_agent_snapshot, get_workspace_agent_history


client = TestClient(
    api_server.app,
    base_url="https://agent.example.test",
    client=("192.0.2.20", 54321),
)


def configure_ingest(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("FX_ALLOWED_HOSTS", "agent.example.test")
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "")
    monkeypatch.setenv("FX_TRUST_PROXY_TLS", "false")
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "workspace-agent.sqlite3"))
    monkeypatch.setenv("ELIA_RESEARCH_INGEST_TOKEN", "workspace-ingest-secret")


def cards_for(symbol="EURUSD"):
    return [
        {"symbol": symbol, "card_type": kind, "status": "OBSERVATION_AVAILABLE",
         "evidence_state": "RESEARCH_ONLY", "decision": "OBSERVE_ONLY",
         "execution_enabled": False, "facts": {"trend": "UP"}}
        for kind in ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")
    ]


def test_ingest_route_is_separately_token_scoped_idempotent_and_research_only(tmp_path, monkeypatch):
    configure_ingest(tmp_path, monkeypatch)
    payload = {"run_id": 42, "generated_at_ms": int(time.time() * 1000),
               "status": "COMPLETED", "cards": cards_for(), "execution_enabled": False}
    denied = client.post("/api/quant/research-agent/ingest", json=payload,
                         headers={"X-Elia-Research-Ingest": "wrong"})
    assert denied.status_code == 401
    first = client.post("/api/quant/research-agent/ingest", json=payload,
                        headers={"X-Elia-Research-Ingest": "workspace-ingest-secret"})
    second = client.post("/api/quant/research-agent/ingest", json=payload,
                         headers={"X-Elia-Research-Ingest": "workspace-ingest-secret"})
    assert first.status_code == second.status_code == 200
    assert first.json()["stored"] == 4
    result = get_workspace_agent_snapshot("EURUSD")
    assert result["contract_version"] == "elia-workspace-cards.v1"
    assert result["state"] == "AVAILABLE"
    assert len(result["cards"]) == 4
    assert all(card["evidence_state"] == "RESEARCH_ONLY" for card in result["cards"])
    assert all(card["decision"] == "OBSERVE_ONLY" for card in result["cards"])
    assert result["execution_enabled"] is False


def test_ingest_token_cannot_trigger_core_scan_or_write_unknown_symbols(tmp_path, monkeypatch):
    configure_ingest(tmp_path, monkeypatch)
    headers = {"X-Elia-Research-Ingest": "workspace-ingest-secret"}
    denied = client.post("/api/research-agent/scan", headers=headers)
    assert denied.status_code == 401
    invalid = client.post(
        "/api/quant/research-agent/ingest",
        json={"run_id": 43, "cards": cards_for("XAUUSD")},
        headers=headers,
    )
    assert invalid.status_code == 422


def test_latest_workspace_cards_become_stale_and_wait_on_old_snapshot(tmp_path, monkeypatch):
    configure_ingest(tmp_path, monkeypatch)
    payload = {"run_id": 44, "generated_at_ms": int(time.time() * 1000) - 240_000,
               "status": "COMPLETED", "cards": cards_for(), "execution_enabled": False}
    response = client.post("/api/quant/research-agent/ingest", json=payload,
                           headers={"X-Elia-Research-Ingest": "workspace-ingest-secret"})
    assert response.status_code == 200
    result = get_workspace_agent_snapshot("EURUSD")
    assert result["state"] == "STALE"


def test_ingest_rejects_partial_card_slots_and_future_timestamp(tmp_path, monkeypatch):
    configure_ingest(tmp_path, monkeypatch)
    headers = {"X-Elia-Research-Ingest": "workspace-ingest-secret"}
    partial = client.post(
        "/api/quant/research-agent/ingest",
        json={"run_id": 45, "generated_at_ms": int(time.time() * 1000),
              "cards": cards_for()[:3], "execution_enabled": False},
        headers=headers,
    )
    future = client.post(
        "/api/quant/research-agent/ingest",
        json={"run_id": 46, "generated_at_ms": int(time.time() * 1000) + 600_000,
              "cards": cards_for(), "execution_enabled": False},
        headers=headers,
    )
    assert partial.status_code == 422
    assert future.status_code == 422


def test_public_app_route_exposes_only_readonly_workspace_cards(tmp_path, monkeypatch):
    configure_ingest(tmp_path, monkeypatch)
    response = client.get("/api/quant/research-agent/cards")
    assert response.status_code == 200
    assert response.json()["state"] == "WAIT"
    assert response.json()["execution_enabled"] is False


def test_ingest_persists_active_signal_history_and_profit_protection_alerts(tmp_path, monkeypatch):
    configure_ingest(tmp_path, monkeypatch)
    now = int(time.time() * 1000)
    signal = {"signal_id":"signal-swing-01","symbol":"EURUSD","horizon":"SWING",
              "direction":"BUY","entry":1.0800,"stop_loss":1.0750,
              "take_profits":[1.0850,1.0900,1.0950],"meta_state":"ACTIVE"}
    watchlist_signal = {"signal_id":"signal-watch-01","symbol":"GBPUSD","horizon":"SCALP",
              "direction":"SELL","entry":1.2700,"stop_loss":1.2750,
              "take_profits":[1.2650],"meta_state":"WATCHLIST"}
    forming_signal = {"signal_id":"signal-forming-01","symbol":"USDJPY","horizon":"REVERSAL",
              "direction":"BUY","entry":155.0,"stop_loss":154.8,
              "take_profits":[155.2],"meta_state":"RESEARCH_ONLY"}
    alert = {"event_id":"protect-event-01","signal_id":"signal-swing-01",
             "symbol":"EURUSD","direction":"BUY","horizon":"SWING",
             "severity":"HIGH","action":"REVIEW_FULL_EXIT",
             "recommendation":"بررسی بستن کامل و تثبیت سود",
             "current_price":1.0870,"profit_pips":70,
             "generated_at_ms":now,"execution_enabled":False}
    candidate_alert = {"event_id":"type4-candidate-01","signal_id":"type4-candidate-01",
               "symbol":"GBPUSD","direction":"SELL","horizon":"REVERSAL",
               "severity":"RESEARCH","action":"TYPE4_RESEARCH_CANDIDATE",
               "alert_type":"TYPE4_RESEARCH_CANDIDATE","entry":1.2700,
               "stop_loss":1.2750,"take_profits":[1.2650,1.2600,1.2550],
               "signal_created_ms":now-60_000,"generated_at_ms":now,
               "tier":"FORMING","tier_index":3,"execution_enabled":False}
    demo_candidate = {"event_id":"demo-candidate-02","signal_id":"demo-candidate-02",
               "symbol":"EURUSD","direction":"BUY","horizon":"SCALP",
               "severity":"VALID","action":"DEMO_SIGNAL_CANDIDATE",
               "alert_type":"DEMO_SIGNAL_CANDIDATE","entry":1.0800,
               "stop_loss":1.0790,"take_profits":[1.0810,1.0820],
               "signal_created_ms":now-30_000,"generated_at_ms":now,
               "tier":"VALID","tier_index":2,"execution_enabled":False}
    review = {"signal_id":"signal-swing-01","status":"TP1_REACHED",
              "highest_target_reached":1,"method":"CLOSED_OHLC_PROXY",
              "execution_enabled":False}
    candidate_review = {"signal_id":"type4-candidate-01","symbol":"GBPUSD",
              "direction":"SELL","horizon":"REVERSAL","entry":1.2700,
              "stop_loss":1.2750,"take_profits":[1.2650,1.2600,1.2550],
              "signal_created_ms":now-60_000,"status":"TP2_REACHED",
              "highest_target_reached":2,"method":"CLOSED_OHLC_PROXY",
              "execution_enabled":False}
    payload = {"run_id":47,"generated_at_ms":now,"status":"COMPLETED",
               "cards":cards_for(),"active_signals":[signal,watchlist_signal,forming_signal],"signal_reviews":[review,candidate_review],
               "protection_alerts":[alert,candidate_alert,demo_candidate],"signal_feed_available":True,
               "execution_enabled":False}
    response = client.post("/api/quant/research-agent/ingest",json=payload,
        headers={"X-Elia-Research-Ingest":"workspace-ingest-secret"})
    assert response.status_code == 200
    history = get_workspace_agent_history(100)
    assert len(history["signals"]) == 5
    by_id = {item["signal_id"]: item for item in history["signals"]}
    assert by_id["signal-swing-01"]["status"] == "ACTIVE"
    assert by_id["signal-swing-01"]["data"]["tier"] == "STRONG"
    assert by_id["signal-swing-01"]["data"]["tier_index"] == 1
    assert by_id["signal-swing-01"]["data"]["review"]["status"] == "TP1_REACHED"
    assert by_id["signal-watch-01"]["status"] == "WATCHLIST"
    assert by_id["signal-watch-01"]["data"]["tier"] == "VALID"
    assert by_id["signal-watch-01"]["data"]["tier_index"] == 2
    assert by_id["signal-forming-01"]["status"] == "RESEARCH_ONLY"
    assert by_id["signal-forming-01"]["data"]["tier"] == "FORMING"
    assert by_id["signal-forming-01"]["data"]["tier_index"] == 3
    assert by_id["type4-candidate-01"]["status"] == "RESEARCH_ONLY"
    assert by_id["type4-candidate-01"]["data"]["review"]["status"] == "TP2_REACHED"
    assert by_id["demo-candidate-02"]["status"] == "RESEARCH_ONLY"
    assert by_id["demo-candidate-02"]["data"]["tier_index"] == 2
    snapshot = get_workspace_agent_snapshot()
    assert len(snapshot["active_signals"]) == 3
    assert snapshot["signal_feed_available"] is True
    assert len(history["protection_alerts"]) == 1
    assert any(x["data"]["action"] == "REVIEW_FULL_EXIT" for x in history["protection_alerts"])
    assert all(x["data"]["action"] != "TYPE4_RESEARCH_CANDIDATE" for x in history["protection_alerts"])
    assert history["execution_enabled"] is False

    # A later cycle must refresh the old candidate's review even when it is no longer current.
    updated_review = {**candidate_review, "status":"STOP_AFTER_TP2",
                      "highest_target_reached":2, "terminal":True}
    later = {**payload, "run_id":48, "generated_at_ms":now+60_000,
             "active_signals":[], "protection_alerts":[],
             "signal_reviews":[updated_review], "signal_feed_available":True}
    later_response = client.post("/api/quant/research-agent/ingest",json=later,
        headers={"X-Elia-Research-Ingest":"workspace-ingest-secret"})
    assert later_response.status_code == 200
    later_history = get_workspace_agent_history(100)
    later_candidate = next(x for x in later_history["signals"] if x["signal_id"]=="type4-candidate-01")
    assert later_candidate["status"] == "NO_LONGER_ACTIVE"
    assert later_candidate["data"]["review"]["status"] == "STOP_AFTER_TP2"
    assert len(later_history["protection_alerts"]) == 1
    assert later_history["protection_alerts"][0]["action"] == "REVIEW_FULL_EXIT"


def test_workspace_agent_history_route_requires_and_accepts_authenticated_user(tmp_path, monkeypatch):
    configure_ingest(tmp_path, monkeypatch)
    monkeypatch.setenv("FX_AUTH_SECRET","x"*48)
    monkeypatch.setenv("FX_ADMIN_USERNAME","operator")
    monkeypatch.setenv("FX_ADMIN_PASSWORD","a-long-test-password-123")
    anonymous=client.get("/api/quant/research-agent/history?limit=100")
    assert anonymous.status_code == 401
    login=client.post("/api/auth/login",json={
        "username":"operator","password":"a-long-test-password-123"})
    assert login.status_code == 200
    token=login.json()["access_token"]
    response=client.get("/api/quant/research-agent/history?limit=100",
        headers={"Authorization":"Bearer "+token})
    assert response.status_code == 200
    assert response.json()["signals"] == []
    assert response.json()["protection_alerts"] == []
    assert response.json()["execution_enabled"] is False


def test_workspace_ingest_widens_candidate_for_live_cards_and_history(tmp_path, monkeypatch):
    configure_ingest(tmp_path, monkeypatch)
    issued = int(time.time() * 1000) - 360_000
    cards = cards_for()
    cards[0]["facts"]["candidate"] = {
        "candidate_id": "workspace-tp-sl-1",
        "direction": "BUY",
        "horizon": "SCALP",
        "generated_at_ms": issued,
        "entry": 1.10000,
        "stop_loss": 1.09950,
        "take_profits": [1.10040, 1.10080, 1.10120],
    }
    cards[0]["facts"]["atr14"] = 0.00080
    response = client.post(
        "/api/quant/research-agent/ingest",
        json={"run_id": 45, "generated_at_ms": issued, "status": "COMPLETED",
              "cards": cards, "execution_enabled": False},
        headers={"X-Elia-Research-Ingest": "workspace-ingest-secret"},
    )
    assert response.status_code == 200
    assert response.json()["history"]["upserted"] == 1

    live = client.get("/api/quant/research-agent/cards").json()
    candidate = live["cards"][0]["facts"]["candidate"]
    assert candidate["stop_loss"] < 1.09950
    assert candidate["take_profits"][0] > 1.10040
    assert candidate["tp_sl_adjustment"]["scope"] == "WORKSPACE_AGENT_ONLY"

    from workspace_agent_signal_history import get_workspace_agent_signal_history
    history = get_workspace_agent_signal_history(limit=20)
    archived = next(item for item in history["items"] if item["signal_id"] == "workspace-tp-sl-1")
    assert archived["stop_loss"] == candidate["stop_loss"]
    assert archived["take_profits"] == candidate["take_profits"]
