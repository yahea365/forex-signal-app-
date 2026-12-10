from app.quant_lab.composite_predictive_brain import build_composite_brain

def _stat(up, down, flat=10):
    return {"state":"FORECAST_AVAILABLE","regime":{"state":"TREND"},
            "horizons":{"24h":{"model_probability_up_pct":up,
                               "model_probability_down_pct":down,
                               "model_probability_flat_pct":flat}}}

def _ai(up, down, flat=10):
    return {"state":"AVAILABLE",
            "horizons":{"24h":{"state":"PREDICTION",
                               "probability_up_pct":up,
                               "probability_down_pct":down,
                               "probability_flat_pct":flat}}}

def test_composite_brain_blends_three_independent_sources_and_is_research_only(tmp_path):
    result=build_composite_brain(
        "EURUSD",
        [{"engine":"SCALP","direction":"BUY","score":75},
         {"engine":"SWING","direction":"BUY","score":70},
         {"engine":"MULTI_DAY","direction":"SELL","score":60}],
        _stat(70,20),_ai(65,25),{"dxy_trend":"SELL","news_state":{"status":"clear"}},
        str(tmp_path/"brain.json"))
    h=result["horizons"]["24h"]
    assert result["state"]=="AVAILABLE"
    assert h["models_used"]==3
    assert h["direction"]=="BUY"
    assert result["trade_vote"] is False
    assert result["execution_enabled"] is False
    assert abs(sum(h["distribution"].values())-1)<0.001

def test_composite_brain_uses_inertia_but_resets_in_stress(tmp_path):
    path=str(tmp_path/"brain.json")
    first=build_composite_brain("EURUSD",[],_stat(80,10),_ai(80,10),{},path)
    second=build_composite_brain("EURUSD",[],_stat(10,80),_ai(10,80),{},path)
    assert second["horizons"]["24h"]["inertia_applied"] is True
    assert second["horizons"]["24h"]["distribution"]["UP"] > second["horizons"]["24h"]["distribution"]["DOWN"]
    # Regime stress suppresses the inertia mechanism and lets new evidence dominate.
    stress_stat=_stat(10,80); stress_stat["regime"]={"state":"STRESS"}
    third=build_composite_brain("EURUSD",[],stress_stat,_ai(10,80),{},path)
    assert third["horizons"]["24h"]["inertia_applied"] is False
    assert third["horizons"]["24h"]["direction"]=="SELL"

def test_composite_brain_abstains_when_no_model_or_technical_evidence(tmp_path):
    result=build_composite_brain("GBPUSD",[],{"state":"WAIT","horizons":{}},
                                 {"state":"SILENCE","horizons":{}},{},
                                 str(tmp_path/"brain.json"))
    assert result["state"]=="WAIT"
    assert result["consensus_24h"]=="WAIT"
    assert result["trade_vote"] is False

def test_composite_brain_maps_scalp_swing_and_multiday_to_distinct_horizons(tmp_path):
    ai={"state":"AVAILABLE","horizons":{
        "30m":{"state":"PREDICTION","probability_down_pct":15,"probability_flat_pct":15,"probability_up_pct":70},
        "4h":{"state":"PREDICTION","probability_down_pct":65,"probability_flat_pct":15,"probability_up_pct":20},
        "24h":{"state":"PREDICTION","probability_down_pct":55,"probability_flat_pct":15,"probability_up_pct":30},
    }}
    signals=[
        {"engine":"SCALP","direction":"BUY"},
        {"engine":"SWING","direction":"SELL"},
        {"engine":"MULTI_DAY","direction":"SELL"},
    ]
    result=build_composite_brain("EURUSD",signals,{"state":"WAIT","horizons":{}},ai,{},str(tmp_path/"brain.json"))
    horizons=result["horizons"]
    assert horizons["30m"]["models_used"] == 2
    assert horizons["4h"]["models_used"] == 2
    assert horizons["30m"]["direction"] == "BUY"
    assert horizons["4h"]["direction"] == "SELL"
    assert result["technical_evidence_by_horizon"]["30m"]["engines"] == ["SCALP"]
    assert result["technical_evidence_by_horizon"]["4h"]["engines"] == ["SWING"]
