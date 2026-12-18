import json
import time
from pathlib import Path

from fastapi.testclient import TestClient
from app.quant_lab import api as quant_api


client=TestClient(quant_api.app,base_url="https://elia-staging.example.test")


def setup_ingest(tmp_path,monkeypatch):
    monkeypatch.setenv("ELIA_RESEARCH_INGEST_TOKEN","test-ingest-token")
    monkeypatch.setenv("FX_APP_DB_PATH",str(tmp_path/"workspace-history.sqlite3"))
    monkeypatch.setattr(quant_api,"_WORKSPACE_AGENT_CARDS_PATH",tmp_path/"agent-cards.json")
    monkeypatch.setattr(quant_api,"_WORKSPACE_AGENT_HISTORY_PATH",tmp_path/"agent-history.json")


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
    assert saved.json()["workspace_history"]["upserted"]==12
    assert saved.json()["execution_enabled"] is False
    history=client.get("/api/quant/research-agent/signal-history?limit=300")
    assert history.status_code==200
    # Fresh cards stay on the live page for five minutes and do not appear in archive.
    assert history.json()["count"]==0
    assert history.json()["items"]==[]
    performance=client.get("/api/quant/research-agent/performance")
    assert performance.status_code==200 and performance.json()["total"]==0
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



def test_workspace_agent_ingest_persists_all_three_signal_tiers_and_history(tmp_path,monkeypatch):
    setup_ingest(tmp_path,monkeypatch)
    now=int(time.time()*1000)
    demo_signals=[
        {"signal_id":"strong-1","symbol":"EURUSD","horizon":"SCALP","direction":"BUY",
         "entry":1.0800,"stop_loss":1.0790,"take_profits":[1.0810,1.0820],
         "meta_state":"ACTIVE","execution_enabled":False},
        {"signal_id":"valid-1","symbol":"GBPUSD","horizon":"SWING","direction":"SELL",
         "entry":1.2700,"stop_loss":1.2750,"take_profits":[1.2650],
         "meta_state":"WATCHLIST","execution_enabled":False},
        {"signal_id":"forming-1","symbol":"USDJPY","horizon":"REVERSAL","direction":"BUY",
         "meta_state":"RESEARCH_ONLY","execution_enabled":False},
    ]
    body=payload()
    body.update({"generated_at_ms":now,"active_signals":demo_signals,
                 "signal_feed_available":True,"protection_alerts":[],"signal_reviews":[],
                 "execution_enabled":False})
    response=client.post("/api/quant/research-agent/ingest",json=body,
        headers={"X-Elia-Research-Ingest":"test-ingest-token"})
    assert response.status_code==200, response.text
    assert response.json()["stored_signals"]==3
    cards=client.get("/api/quant/research-agent/cards").json()
    assert len(cards["active_signals"])==3
    assert {x["tier"] for x in cards["active_signals"]}=={"STRONG","VALID","FORMING"}
    history=client.get("/api/quant/research-agent/history?limit=100").json()
    by_id={x["signal_id"]:x for x in history["signals"]}
    assert by_id["strong-1"]["status"]=="ACTIVE"
    assert by_id["strong-1"]["data"]["tier_index"]==1
    assert by_id["valid-1"]["status"]=="WATCHLIST"
    assert by_id["valid-1"]["data"]["tier_index"]==2
    assert by_id["forming-1"]["status"]=="RESEARCH_ONLY"
    assert by_id["forming-1"]["data"]["tier_index"]==3
    assert by_id["forming-1"]["data"]["entry"] is None
    assert by_id["forming-1"]["data"]["take_profits"]==[]
    assert history["execution_enabled"] is False



def test_workspace_live_cards_filter_by_signal_age_while_history_keeps_all(tmp_path,monkeypatch):
    setup_ingest(tmp_path,monkeypatch)
    now=int(time.time()*1000)
    body=payload()
    body["generated_at_ms"]=now
    body["cards"][0]["facts"]["candidate"]={
        "candidate_id":"workspace:old-card","direction":"BUY",
        "signal_created_ms":now-360_000,"entry":1.1,"stop_loss":1.099,
        "take_profits":[1.101,1.102,1.103]
    }
    response=client.post("/api/quant/research-agent/ingest",json=body,
        headers={"X-Elia-Research-Ingest":"test-ingest-token"})
    assert response.status_code==200,response.text
    live=client.get("/api/quant/research-agent/cards").json()
    assert live["total_cards"]==12
    assert live["fresh_card_count"]==11
    assert live["archived_card_count"]==1
    assert len(live["cards"])==11
    history=client.get("/api/quant/research-agent/signal-history?limit=300").json()
    assert history["count"]==1
    assert [item["signal_id"] for item in history["items"]]==["workspace:old-card"]
    old=history["items"][0]
    assert old["archive_state"]=="ARCHIVED"
    assert old["review"]["status"]=="WAITING_FOR_CLOSED_BAR"

def test_workspace_agent_archived_only_history_contains_old_workspace_cards(tmp_path,monkeypatch):
    setup_ingest(tmp_path,monkeypatch)
    body=payload()
    body["generated_at_ms"]=int(time.time()*1000)-360_000
    saved=client.post("/api/quant/research-agent/ingest",json=body,
        headers={"X-Elia-Research-Ingest":"test-ingest-token"})
    assert saved.status_code==200, saved.text
    history=client.get("/api/quant/research-agent/signal-history?limit=300").json()
    assert history["count"]==12
    assert all(item["source"]=="WORKSPACE_AGENT" for item in history["items"])
    assert all(item["archive_state"]=="ARCHIVED" for item in history["items"])
    assert all(item["review"]["status"]=="OBSERVATION_ONLY" for item in history["items"])
