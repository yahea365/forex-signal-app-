import json
import time
from pathlib import Path

from fastapi.testclient import TestClient
from app.quant_lab import api as quant_api


client=TestClient(quant_api.app,base_url="https://elia-staging.example.test")


def setup_ingest(tmp_path,monkeypatch):
    monkeypatch.setenv("ELIA_RESEARCH_INGEST_TOKEN","test-ingest-token")
    monkeypatch.setattr(quant_api,"_WORKSPACE_AGENT_CARDS_PATH",tmp_path/"agent-cards.json")


def full_cards():
    return [
        {"symbol":symbol,"card_type":kind,"status":"OBSERVATION_AVAILABLE",
         "evidence_state":"RESEARCH_ONLY","decision":"OBSERVE_ONLY",
         "execution_enabled":False,"facts":{"trend":"UP"}}
        for symbol in ("EURUSD","GBPUSD","USDJPY")
        for kind in ("SCALP","SWING","MULTI_DAY","FUTURE_TURNING_POINT")
    ]


def payload():
    return {"contract_version":"elia-workspace-cards.v1","run_id":123,
        "generated_at_ms":int(time.time()*1000),"status":"COMPLETED",
        "cards":full_cards(),"execution_enabled":False}


def test_workspace_agent_ingest_is_token_scoped_research_only_and_readable(tmp_path,monkeypatch):
    setup_ingest(tmp_path,monkeypatch)
    denied=client.post("/api/quant/research-agent/ingest",json=payload(),
        headers={"X-Elia-Research-Ingest":"wrong"})
    assert denied.status_code==401
    saved=client.post("/api/quant/research-agent/ingest",json=payload(),
        headers={"X-Elia-Research-Ingest":"test-ingest-token"})
    assert saved.status_code==200
    assert saved.json()["stored"]==12
    assert saved.json()["execution_enabled"] is False
    read=client.get("/api/quant/research-agent/cards")
    assert read.status_code==200
    assert read.json()["state"]=="AVAILABLE"
    assert len(read.json()["cards"])==12
    assert all(c["evidence_state"]=="RESEARCH_ONLY" and c["decision"]=="OBSERVE_ONLY"
        and c["execution_enabled"] is False for c in read.json()["cards"])


def test_workspace_agent_ingest_rejects_missing_slots_and_execution_flags(tmp_path,monkeypatch):
    setup_ingest(tmp_path,monkeypatch)
    headers={"X-Elia-Research-Ingest":"test-ingest-token"}
    incomplete=payload(); incomplete["cards"]=incomplete["cards"][:11]
    assert client.post("/api/quant/research-agent/ingest",json=incomplete,headers=headers).status_code==422
    enabled=payload(); enabled["cards"][0]["decision"]="ACTIVE"
    assert client.post("/api/quant/research-agent/ingest",json=enabled,headers=headers).status_code==422
    assert not (tmp_path/"agent-cards.json").exists()


def test_workspace_agent_cards_endpoint_filters_symbol_and_returns_wait_when_empty(tmp_path,monkeypatch):
    setup_ingest(tmp_path,monkeypatch)
    wait=client.get("/api/quant/research-agent/cards")
    assert wait.status_code==200 and wait.json()["state"]=="WAIT"
    saved=client.post("/api/quant/research-agent/ingest",json=payload(),
        headers={"X-Elia-Research-Ingest":"test-ingest-token"})
    assert saved.status_code==200
    filtered=client.get("/api/quant/research-agent/cards?symbol=GBPUSD")
    assert len(filtered.json()["cards"])==4
    assert {c["symbol"] for c in filtered.json()["cards"]}=={"GBPUSD"}
