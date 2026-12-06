import hashlib
import pytest
from research_evidence_governance_steps341_390 import (
    audit_quote_rows, dataset_manifest, chronological_walk_forward,
    evaluate_research_gate, paper_observation_record, verify_manifest
)

def rows(n=60):
    return [{"symbol":"EUR/USD","source_timestamp_ms":1700000000000+i*300000,
             "bid":1.1+i*.00001,"ask":1.1001+i*.00001} for i in range(n)]

def test_quote_audit_valid():
    r=audit_quote_rows(rows(),symbol="EUR/USD",max_spread_pips=2)
    assert r["status"]=="PASS" and r["accepted"]==60 and not r["signal_eligible"]

@pytest.mark.parametrize("bad,reason", [
    ({"symbol":"USDJPY","source_timestamp_ms":1,"bid":1,"ask":1.1},"symbol_mismatch"),
    ({"symbol":"EUR/USD","source_timestamp_ms":1,"bid":0,"ask":1},"invalid_bid_ask"),
    ({"symbol":"EUR/USD","source_timestamp_ms":1,"bid":1.1,"ask":1.0},"invalid_bid_ask"),
    ({"symbol":"EUR/USD","source_timestamp_ms":1,"bid":1,"ask":1.01},"spread_above_limit"),
    ({"symbol":"EUR/USD","source_timestamp_ms":True,"bid":1,"ask":1.1},"invalid_timestamp"),
    ({"symbol":"EUR/USD","source_timestamp_ms":1,"bid":float("nan"),"ask":1.1},"invalid_bid_ask"),
])
def test_quote_audit_rejects_bad_rows(bad,reason):
    r=audit_quote_rows([bad],symbol="EUR/USD",max_spread_pips=2)
    assert r["status"]=="REJECT" and r["rejected"]==1 and r["rows"]==[]
    assert r["signal_eligible"] is False

def test_duplicate_and_order_rejected():
    x=rows(3); x[1]=dict(x[0])
    assert audit_quote_rows(x,symbol="EUR/USD",max_spread_pips=2)["rejected"]==1
    x=rows(3); x[2]["source_timestamp_ms"]=x[0]["source_timestamp_ms"]-1
    assert audit_quote_rows(x,symbol="EUR/USD",max_spread_pips=2)["rejected"]==1

def test_gap_reported_without_filling():
    x=rows(3); x[2]["source_timestamp_ms"]+=900000
    r=audit_quote_rows(x,symbol="EUR/USD",max_spread_pips=2,max_gap_ms=600000)
    assert r["gaps"] and r["accepted"]==3

@pytest.mark.parametrize("sym",["EUR/USD","GBP/USD"])
def test_supported_symbols(sym):
    x=rows(2)
    for r in x:r["symbol"]=sym
    assert audit_quote_rows(x,symbol=sym,max_spread_pips=2)["status"]=="PASS"

@pytest.mark.parametrize("sym",["USDJPY","",None])
def test_unsupported_symbol(sym):
    with pytest.raises(ValueError): audit_quote_rows([],symbol=sym,max_spread_pips=2)

@pytest.mark.parametrize("v",[0,-1,float("nan"),float("inf"),True])
def test_bad_spread_threshold(v):
    with pytest.raises(ValueError): audit_quote_rows([],symbol="EUR/USD",max_spread_pips=v)

def test_manifest_hash_and_verification(tmp_path):
    p=tmp_path/"quotes.csv"; p.write_text("timestamp,bid,ask\n1,1,1.1\n")
    m=dataset_manifest(p,symbol="EUR/USD",timeframe="M5",source_label="offline test")
    assert verify_manifest(m,p) and m["evidence_status"]=="UNVERIFIED"
    p.write_text("changed")
    assert not verify_manifest(m,p)

def test_manifest_rejects_invalid_metadata(tmp_path):
    p=tmp_path/"x"; p.write_text("x")
    with pytest.raises(ValueError): dataset_manifest(p,symbol="USDJPY",timeframe="M5",source_label="x")
    with pytest.raises(ValueError): dataset_manifest(p,symbol="EUR/USD",timeframe="M1",source_label="x")
    with pytest.raises(ValueError): dataset_manifest(p,symbol="EUR/USD",timeframe="M5",source_label="")

def test_walk_forward_contiguous():
    ts=[1700000000000+i*60000 for i in range(100)]
    r=chronological_walk_forward(ts,min_each=10)
    assert r["status"]=="PASS" and r["counts"]=={"train":60,"validation":20,"test":20}
    assert r["shuffled"] is False and r["overlap"] is False

def test_walk_forward_no_leakage_boundaries():
    ts=[1700000000000+i*60000 for i in range(100)]
    r=chronological_walk_forward(ts)
    a,b,c=(r["ranges"][k] for k in ("train","validation","test"))
    assert a["end_index_exclusive"]==b["start_index"]
    assert b["end_index_exclusive"]==c["start_index"]
    assert a["end_timestamp_ms"]<b["start_timestamp_ms"]<c["start_timestamp_ms"]

def test_walk_forward_insufficient():
    r=chronological_walk_forward([1700000000000+i for i in range(20)],min_each=10)
    assert r["status"]=="INSUFFICIENT_SAMPLE"

@pytest.mark.parametrize("ts",[
    [1700000000000,1700000000000],
    [1700000000001,1700000000000],
    [None,1700000000000],
    ["2026-01-01T00:00:00","2026-01-02T00:00:00"],
])
def test_walk_forward_rejects_invalid_time(ts):
    with pytest.raises(ValueError): chronological_walk_forward(ts)

def test_walk_forward_rejects_fraction_sum():
    with pytest.raises(ValueError):
        chronological_walk_forward([],train_fraction=.8,validation_fraction=.3)

def test_research_gate_holds_unverified():
    r=evaluate_research_gate(data_audit={"status":"PASS"},manifest={"provenance_verified":False},
      split={"status":"PASS","overlap":False},cost_model_verified=True,independent_source_verified=True)
    assert r["status"]=="RESEARCH_HOLD" and "PROVENANCE_UNVERIFIED" in r["reasons"]

def test_research_gate_requires_all_evidence():
    d={"status":"PASS"}; m={"provenance_verified":True}; s={"status":"PASS","overlap":False}
    assert evaluate_research_gate(data_audit=d,manifest=m,split=s,cost_model_verified=True,
      independent_source_verified=True)["status"]=="READY_FOR_OFFLINE_RESEARCH"
    for kw in [{"cost_model_verified":False},{"independent_source_verified":False}]:
        args=dict(data_audit=d,manifest=m,split=s,cost_model_verified=True,independent_source_verified=True);args.update(kw)
        assert evaluate_research_gate(**args)["status"]=="RESEARCH_HOLD"

def test_paper_observation_is_passive():
    h=hashlib.sha256(b"evidence").hexdigest()
    r=paper_observation_record(signal_id="s1",symbol="EUR/USD",observed_at="2026-12-01T00:00:00Z",direction="WAIT",evidence_hash=h)
    assert r["order_created"] is False and r["order_sent"] is False
    assert "volume" not in r and "broker" not in r

@pytest.mark.parametrize("kwargs",[
    {"signal_id":"","symbol":"EUR/USD","observed_at":1,"direction":"BUY","evidence_hash":"0"*64},
    {"signal_id":"x","symbol":"USDJPY","observed_at":1,"direction":"BUY","evidence_hash":"0"*64},
    {"signal_id":"x","symbol":"EUR/USD","observed_at":1,"direction":"HOLD","evidence_hash":"0"*64},
    {"signal_id":"x","symbol":"EUR/USD","observed_at":1,"direction":"BUY","evidence_hash":"bad"},
])
def test_paper_observation_rejects_bad_input(kwargs):
    with pytest.raises(ValueError): paper_observation_record(**kwargs)

def test_naive_timestamp_rejected():
    with pytest.raises(ValueError):
        paper_observation_record(signal_id="x",symbol="EUR/USD",observed_at="2026-01-01T00:00:00",direction="WAIT",evidence_hash="0"*64)

def test_manifest_never_promotes_to_live(tmp_path):
    p=tmp_path/"x.csv";p.write_text("x")
    m=dataset_manifest(p,symbol="GBP/USD",timeframe="H1",source_label="feed",provenance_verified=True)
    assert m["live_data"] is False and m["signal_eligible"] is False and m["execution_enabled"] is False

def test_gate_fail_closed_when_split_overlap():
    r=evaluate_research_gate(data_audit={"status":"PASS"},manifest={"provenance_verified":True},
      split={"status":"PASS","overlap":True},cost_model_verified=True,independent_source_verified=True)
    assert r["status"]=="RESEARCH_HOLD"
