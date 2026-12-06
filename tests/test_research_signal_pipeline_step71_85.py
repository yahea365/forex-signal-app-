import math
import pytest
import research_signal_pipeline_step71_85 as pipe


def candidate():
    return {"symbol":"EURUSD", "mode":"SCALP", "side":"BUY", "score":90,
            "risk_plan":{"entry_reference":1.1002,"stop_loss_reference":1.0987,
                         "take_profit_references":[1.1017,1.1032,1.1047]}}


def bars(n=100):
    out=[]
    for i in range(n):
        c=1.1 + i*0.00001 + 0.00025*math.sin(i*0.8)
        o=c-0.00003
        out.append({"ts":i*900000,"open":o,"high":max(o,c)+0.00012,
                    "low":min(o,c)-0.00012,"close":c,"complete":True})
    return out


def payload():
    return {"symbol":"EURUSD","mode":"SCALP","now_ms":1_800_000_000_000,
            "quote":{"bid":1.1000,"ask":1.10005,"ts":1_800_000_000_000},
            "bars":{"M15":bars()}}


def config():
    return {"cost_profiles":{"EURUSD":{"spread_pips":0.5,
            "commission_pips_round_turn":0.2,"slippage_pips_round_turn":0.2}},
            "allowed_volatility":["LOW","NORMAL","HIGH"]}


def patch_base(monkeypatch, status="CANDIDATE"):
    monkeypatch.setattr(pipe, "analyze_opportunity", lambda p: {
        "status":status,"candidate":candidate() if status=="CANDIDATE" else None,
        "signal_eligible":False,"execution_enabled":False})
    monkeypatch.setattr(pipe, "rsi_divergence", lambda rows: {"state":"NONE"})
    monkeypatch.setattr(pipe, "liquidity_sweep", lambda rows: {"state":"NONE"})
    monkeypatch.setattr(pipe, "supply_demand_zones", lambda rows: {"demand":[],"supply":[]})
    monkeypatch.setattr(pipe, "structure_shift", lambda rows, bias: {"state":"NONE"})
    monkeypatch.setattr(pipe, "volatility_regime", lambda rows: {"state":"NORMAL"})


def test_pipeline_preserves_wait_from_base_engine(monkeypatch):
    patch_base(monkeypatch, "WAIT")
    result=pipe.evaluate_research_candidate(payload(), config())
    assert result["status"]=="WAIT" and result["execution_enabled"] is False


def test_pipeline_requires_cost_profile(monkeypatch):
    patch_base(monkeypatch)
    result=pipe.evaluate_research_candidate(payload(), {})
    assert result["status"]=="WAIT" and "هزینه" in result["reason"]


def test_pipeline_returns_research_candidate_only(monkeypatch):
    patch_base(monkeypatch)
    result=pipe.evaluate_research_candidate(payload(), config())
    assert result["status"]=="RESEARCH_CANDIDATE"
    assert result["signal_eligible"] is False and result["execution_enabled"] is False
    assert result["candidate"]["research_status"]=="RESEARCH_CANDIDATE_ONLY"


def test_pipeline_uses_max_of_observed_and_configured_spread(monkeypatch):
    patch_base(monkeypatch)
    p=payload(); p["quote"]["ask"]=1.1001
    result=pipe.evaluate_research_candidate(p, config())
    assert result["candidate"]["risk_plan"]["net_rr_costs"]["spread_pips"]==pytest.approx(1.0)


def test_pipeline_rejects_opposite_rsi_divergence(monkeypatch):
    patch_base(monkeypatch)
    monkeypatch.setattr(pipe,"rsi_divergence",lambda rows:{"state":"BEARISH_REGULAR"})
    assert pipe.evaluate_research_candidate(payload(),config())["status"]=="WAIT"


def test_pipeline_rejects_conflicting_divergence(monkeypatch):
    patch_base(monkeypatch)
    monkeypatch.setattr(pipe,"rsi_divergence",lambda rows:{"state":"CONFLICTING"})
    assert pipe.evaluate_research_candidate(payload(),config())["status"]=="WAIT"


def test_pipeline_rejects_opposing_liquidity_sweep(monkeypatch):
    patch_base(monkeypatch)
    monkeypatch.setattr(pipe,"liquidity_sweep",lambda rows:{"state":"BUY_SIDE_SWEEP"})
    assert pipe.evaluate_research_candidate(payload(),config())["status"]=="WAIT"


def test_pipeline_rejects_opposing_choch(monkeypatch):
    patch_base(monkeypatch)
    monkeypatch.setattr(pipe,"structure_shift",lambda rows,bias:{"state":"BEARISH_CHOCH"})
    assert pipe.evaluate_research_candidate(payload(),config())["status"]=="WAIT"


def test_pipeline_rejects_ambiguous_structure_shift(monkeypatch):
    patch_base(monkeypatch)
    monkeypatch.setattr(pipe,"structure_shift",lambda rows,bias:{"state":"AMBIGUOUS"})
    assert pipe.evaluate_research_candidate(payload(),config())["status"]=="WAIT"


def test_pipeline_rejects_unapproved_volatility(monkeypatch):
    patch_base(monkeypatch)
    monkeypatch.setattr(pipe,"volatility_regime",lambda rows:{"state":"HIGH"})
    cfg=config(); cfg["allowed_volatility"]=["NORMAL"]
    assert pipe.evaluate_research_candidate(payload(),cfg)["status"]=="WAIT"


def test_pipeline_rejects_invalid_cost_profile(monkeypatch):
    patch_base(monkeypatch)
    cfg=config(); cfg["cost_profiles"]["EURUSD"]["slippage_pips_round_turn"]=-1
    assert pipe.evaluate_research_candidate(payload(),cfg)["status"]=="WAIT"


def test_pipeline_rejects_nan_cost_profile(monkeypatch):
    patch_base(monkeypatch)
    cfg=config(); cfg["cost_profiles"]["EURUSD"]["spread_pips"]=float("nan")
    assert pipe.evaluate_research_candidate(payload(),cfg)["status"]=="WAIT"


def test_pipeline_rejects_bad_base_bars(monkeypatch):
    patch_base(monkeypatch)
    p=payload(); p["bars"]["M15"][-1]["complete"]=False
    assert pipe.evaluate_research_candidate(p,config())["status"]=="WAIT"


def test_pipeline_rejects_stale_quote_even_if_base_mocked(monkeypatch):
    patch_base(monkeypatch)
    p=payload(); p["quote"]["ts"]-=60_000
    assert pipe.evaluate_research_candidate(p,config())["status"]=="WAIT"


def test_pipeline_rejects_future_quote(monkeypatch):
    patch_base(monkeypatch)
    p=payload(); p["quote"]["ts"]+=1
    assert pipe.evaluate_research_candidate(p,config())["status"]=="WAIT"


def test_pipeline_rejects_missing_timeframe_bars(monkeypatch):
    patch_base(monkeypatch)
    p=payload(); p["bars"]={}
    assert pipe.evaluate_research_candidate(p,config())["status"]=="WAIT"


def test_candidate_fingerprint_stable_inside_bucket():
    a=pipe.candidate_fingerprint(symbol="EURUSD",mode="SCALP",side="BUY",entry=1.1,quote_ts=90_001)
    b=pipe.candidate_fingerprint(symbol="EURUSD",mode="SCALP",side="BUY",entry=1.10001,quote_ts=90_010)
    assert a==b


def test_candidate_fingerprint_changes_by_side():
    a=pipe.candidate_fingerprint(symbol="EURUSD",mode="SCALP",side="BUY",entry=1.1,quote_ts=90_001)
    b=pipe.candidate_fingerprint(symbol="EURUSD",mode="SCALP",side="SELL",entry=1.1,quote_ts=90_001)
    assert a!=b


def test_candidate_fingerprint_rejects_invalid_identity():
    with pytest.raises(ValueError):
        pipe.candidate_fingerprint(symbol="BTCUSD",mode="SCALP",side="BUY",entry=1.1,quote_ts=1)


def test_lifecycle_active_when_references_valid():
    c=candidate(); c["expires_at_ms"]=1000; c["candidate_id"]="abc"
    assert pipe.assess_candidate_lifecycle(c,now_ms=500,bid=1.1,ask=1.1001)["status"]=="ACTIVE_RESEARCH_ONLY"


def test_lifecycle_expires_at_deadline():
    c=candidate(); c["expires_at_ms"]=1000
    assert pipe.assess_candidate_lifecycle(c,now_ms=1000,bid=1.1,ask=1.1001)["status"]=="EXPIRED"


def test_lifecycle_buy_stop_invalidation():
    c=candidate(); c["expires_at_ms"]=1000
    assert pipe.assess_candidate_lifecycle(c,now_ms=500,bid=1.0987,ask=1.0988)["status"]=="INVALIDATED"


def test_lifecycle_sell_stop_invalidation():
    c=candidate(); c["side"]="SELL"; c["risk_plan"]["stop_loss_reference"]=1.101
    c["expires_at_ms"]=1000
    assert pipe.assess_candidate_lifecycle(c,now_ms=500,bid=1.101,ask=1.1011)["status"]=="INVALIDATED"


def test_lifecycle_rejects_invalid_spread():
    c=candidate(); c["expires_at_ms"]=1000
    assert pipe.assess_candidate_lifecycle(c,now_ms=500,bid=1.1,ask=1.09)["status"]=="INVALID"


def test_deduplicator_rejects_duplicate_and_expired():
    d=pipe.CandidateDeduplicator()
    c={"candidate_id":"x","expires_at_ms":2000}
    assert d.accept(c,now_ms=1000) is True
    assert d.accept(c,now_ms=1000) is False
    assert d.accept(c,now_ms=2000) is False


def test_deduplicator_evicts_expired_entries():
    d=pipe.CandidateDeduplicator(max_items=2)
    assert d.accept({"candidate_id":"a","expires_at_ms":1500},now_ms=1000)
    assert d.accept({"candidate_id":"b","expires_at_ms":3000},now_ms=1000)
    assert d.accept({"candidate_id":"c","expires_at_ms":4000},now_ms=2000)
    assert len(d._seen)==2


def test_safe_summary_never_enables_signal_or_execution():
    result={"status":"RESEARCH_CANDIDATE","candidate":{"candidate_id":"id","symbol":"EURUSD",
        "mode":"SCALP","side":"BUY","score":90,"created_at_ms":1,"expires_at_ms":2,
        "risk_plan":{"entry_reference":1.1},"advanced_diagnostics":{},"research_status":"RESEARCH_CANDIDATE_ONLY"},
        "signal_eligible":True,"execution_enabled":True}
    out=pipe.safe_candidate_summary(result)
    assert out["signal_eligible"] is False and out["execution_enabled"] is False


def test_safe_summary_rejects_nan_payload():
    result={"status":"RESEARCH_CANDIDATE","candidate":{"score":float("nan")}}
    with pytest.raises(ValueError): pipe.safe_candidate_summary(result)


def test_no_base_candidate_never_runs_advanced_gates(monkeypatch):
    patch_base(monkeypatch,"WAIT")
    monkeypatch.setattr(pipe,"rsi_divergence",lambda rows:pytest.fail("must not run"))
    assert pipe.evaluate_research_candidate(payload(),config())["status"]=="WAIT"


def test_pipeline_reanchors_risk_levels_to_current_ask(monkeypatch):
    patch_base(monkeypatch)
    result=pipe.evaluate_research_candidate(payload(),config())
    plan=result["candidate"]["risk_plan"]
    assert plan["entry_reference"]==pytest.approx(1.10005)
    assert plan["stop_loss_reference"]==pytest.approx(1.09855)
    assert plan["take_profit_references"][1]==pytest.approx(1.10305)


def test_pipeline_blocks_when_costs_destroy_net_reward(monkeypatch):
    patch_base(monkeypatch)
    cfg=config(); cfg["cost_profiles"]["EURUSD"]={"spread_pips":30,
        "commission_pips_round_turn":10,"slippage_pips_round_turn":10}
    assert pipe.evaluate_research_candidate(payload(),cfg)["status"]=="WAIT"
