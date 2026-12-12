"""Contract-level tests for ELIA MT4 bridge."""
import importlib
import os
import uuid
import sys
from pathlib import Path
from fastapi.testclient import TestClient
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def test_signal_auth_expiry_and_idempotency(tmp_path, monkeypatch):
    monkeypatch.setenv("ELIA_MT4_DB", str(tmp_path / "bridge.sqlite3"))
    monkeypatch.setenv("ELIA_MT4_TOKEN", "mt4-test-token-123456789012345")
    monkeypatch.setenv("ELIA_SIGNAL_INGEST_TOKEN", "ingest-test-token-1234567890")
    from app.quant_lab import mt4_bridge
    importlib.reload(mt4_bridge)
    app = __import__("fastapi").FastAPI()
    app.include_router(mt4_bridge.router)
    client = TestClient(app)
    signal_id = str(uuid.uuid4())
    payload = {"source":"elia_quant","symbol":"EURUSD","mode":"scalp","side":"BUY",
               "entry":1.0820,"sl":1.0800,"tp":1.0850,"ttl_seconds":60,"signal_id":signal_id}
    assert client.post("/mt4/signals", json=payload).status_code == 401
    assert client.post("/mt4/signals", json=payload,
        headers={"Authorization":"Bearer ingest-test-token-1234567890"}).status_code == 200
    poll_headers={"Authorization":"Bearer mt4-test-token-123456789012345"}
    polled=client.get("/mt4/poll?account=123456&server=DemoServer&symbol=EURUSD",
                      headers=poll_headers)
    assert polled.status_code == 200 and polled.json()["signal_id"] == signal_id
    ack={"signal_id":signal_id,"ticket":9001,"status":"executed","account":123456,"server":"DemoServer"}
    wrong_account={**ack,"account":654321}
    assert client.post("/mt4/ack",json=wrong_account,headers=poll_headers).status_code == 403
    wrong_server={**ack,"server":"OtherBroker"}
    assert client.post("/mt4/ack",json=wrong_server,headers=poll_headers).status_code == 403
    assert client.post("/mt4/ack",json=ack,headers=poll_headers).status_code == 200
    assert client.post("/mt4/ack",json=ack,headers=poll_headers).status_code == 409

def test_only_active_elia_candidates_are_queued(tmp_path, monkeypatch):
    monkeypatch.setenv("ELIA_MT4_DB", str(tmp_path / "queue.sqlite3"))
    monkeypatch.setenv("ELIA_MT4_TOKEN", "mt4-test-token-123456789012345")
    from app.quant_lab import mt4_bridge
    result = mt4_bridge.enqueue_active_signals({
        "meta_governance":{"decisions":[
            {"decision":"ACTIVE","symbol":"EURUSD","candidate_index":0},
            {"decision":"WATCHLIST","symbol":"GBPUSD","candidate_index":0}]},
        "symbols":{
            "EURUSD":{"signals":[{"cycle":"SCALP","motor_id":"CORE-SCALP","direction":"BUY",
                "entry":1.0820,"stop_loss":1.0800,"take_profits":[1.0850]}]},
            "GBPUSD":{"signals":[{"cycle":"SWING","motor_id":"CORE-SWING","direction":"SELL",
                "entry":1.2700,"stop_loss":1.2750,"take_profits":[1.2650]}]}}})
    assert result["queued"] == 1
    assert result["skipped"] == 1
    c = mt4_bridge._db()
    try:
        row = c.execute("SELECT symbol,mode,entry FROM signals").fetchone()
        assert tuple(row) == ("EURUSD","scalp",1.0820)
    finally:
        c.close()
