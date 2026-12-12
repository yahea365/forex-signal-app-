"""Contract-level tests for ELIA MT4 bridge."""
import importlib
import os
import uuid
import time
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
               "entry":1.0820,"sl":1.0800,"tp":1.0850,"risk_multiplier":0.5,"ttl_seconds":60,"signal_id":signal_id}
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
                "entry":1.0820,"stop_loss":1.0800,"take_profits":[1.0850],
                "risk_governance":{"risk_budget_multiplier":0.5}}]},
            "GBPUSD":{"signals":[{"cycle":"SWING","motor_id":"CORE-SWING","direction":"SELL",
                "entry":1.2700,"stop_loss":1.2750,"take_profits":[1.2650]}]}}})
    assert result["queued"] == 1
    assert result["skipped"] == 1
    c = mt4_bridge._db()
    try:
        row = c.execute("SELECT symbol,mode,entry,risk_multiplier FROM signals").fetchone()
        assert tuple(row) == ("EURUSD","scalp",1.0820,0.5)
    finally:
        c.close()

def test_expired_signal_is_not_delivered_and_lease_can_be_reassigned(tmp_path, monkeypatch):
    monkeypatch.setenv("ELIA_MT4_DB", str(tmp_path / "lease.sqlite3"))
    monkeypatch.setenv("ELIA_MT4_TOKEN", "mt4-test-token-123456789012345")
    monkeypatch.setenv("ELIA_SIGNAL_INGEST_TOKEN", "ingest-test-token-1234567890")
    from app.quant_lab import mt4_bridge
    import importlib
    importlib.reload(mt4_bridge)
    app = __import__("fastapi").FastAPI()
    app.include_router(mt4_bridge.router)
    client = TestClient(app)
    ingest={"Authorization":"Bearer ingest-test-token-1234567890"}
    auth={"Authorization":"Bearer mt4-test-token-123456789012345"}
    expired_id=str(uuid.uuid4())
    base={"source":"elia_quant","symbol":"EURUSD","mode":"scalp","side":"BUY",
          "entry":1.0820,"sl":1.0800,"tp":1.0850,"ttl_seconds":60}
    assert client.post("/mt4/signals",json={**base,"signal_id":expired_id},headers=ingest).status_code==200
    c=mt4_bridge._db()
    c.execute("UPDATE signals SET expires=? WHERE id=?",(time.time()-1,expired_id)); c.commit(); c.close()
    empty=client.get("/mt4/poll?account=100&server=BrokerA&symbol=EURUSD",headers=auth)
    assert empty.json()["status"]=="empty"
    live_id=str(uuid.uuid4())
    assert client.post("/mt4/signals",json={**base,"signal_id":live_id},headers=ingest).status_code==200
    first=client.get("/mt4/poll?account=100&server=BrokerA&symbol=EURUSD",headers=auth)
    assert first.json()["signal_id"]==live_id
    c=mt4_bridge._db()
    c.execute("UPDATE signals SET lease_until=0 WHERE id=?",(live_id,)); c.commit(); c.close()
    second=client.get("/mt4/poll?account=200&server=BrokerB&symbol=EURUSD",headers=auth)
    assert second.json()["signal_id"]==live_id
    ack={"signal_id":live_id,"ticket":9002,"status":"executed","account":200,"server":"BrokerB"}
    assert client.post("/mt4/ack",json={**ack,"account":100,"server":"BrokerA"},headers=auth).status_code==403
    assert client.post("/mt4/ack",json=ack,headers=auth).status_code==200
