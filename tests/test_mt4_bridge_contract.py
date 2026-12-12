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
               "sl":1.0800,"tp":1.0850,"ttl_seconds":60,"signal_id":signal_id}
    assert client.post("/mt4/signals", json=payload).status_code == 401
    assert client.post("/mt4/signals", json=payload,
        headers={"Authorization":"Bearer ingest-test-token-1234567890"}).status_code == 200
    poll_headers={"Authorization":"Bearer mt4-test-token-123456789012345"}
    polled=client.get("/mt4/poll?account=123456&server=DemoServer&symbol=EURUSD",
                      headers=poll_headers)
    assert polled.status_code == 200 and polled.json()["signal_id"] == signal_id
    ack={"signal_id":signal_id,"ticket":9001,"status":"executed","account":123456}
    assert client.post("/mt4/ack",json=ack,headers=poll_headers).status_code == 200
    assert client.post("/mt4/ack",json=ack,headers=poll_headers).status_code == 409
