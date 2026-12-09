from app.quant_lab.ensemble_overlay import build_ensemble, validate_rate_differentials
from app.quant_lab.price_attractors import detect_price_attractors

def test_ensemble_requires_two_models_and_never_votes():
    a={"horizons":{"24h":{"probabilities":{"DOWN":.1,"FLAT":.2,"UP":.7}}}}
    b={"horizons":{"24h":{"probability_down_pct":10,"probability_flat_pct":20,"probability_up_pct":70}}}
    out=build_ensemble(a,b)
    assert out["state"]=="AGREE" and out["leading_class"]=="UP"
    assert out["trade_vote"] is False
    assert build_ensemble(a,{})["state"]=="INSUFFICIENT_MODELS"

def test_rate_context_requires_fresh_sourced_yields():
    now=2_000_000_000_000
    ctx={"US":{"yield_pct":4.1,"ts":now-1000,"source":"feed"},
         "DE":{"yield_pct":2.2,"ts":now-1000,"source":"feed"}}
    out=validate_rate_differentials(ctx,"EURUSD",now)
    assert out["state"]=="READY" and out["spread_percentage_points"]==1.9
    ctx["DE"]["ts"]=now-10*24*60*60*1000
    assert validate_rate_differentials(ctx,"EURUSD",now)["state"]=="STALE_OR_INVALID"

def test_attractor_diagnostic_is_explicitly_heuristic():
    rows=[{"high":1.1+(i%3)*.00001,"low":1.099,"close":1.0995} for i in range(40)]
    out=detect_price_attractors(rows)
    assert out["state"]=="AVAILABLE"
    assert "اکتشافی" in out["warning"]

def test_ensemble_abstains_when_one_model_has_no_distribution():
    a={"horizons":{"24h":{"probabilities":{"DOWN":.2,"FLAT":.3,"UP":.5}}}}
    assert build_ensemble(a,{})["state"]=="INSUFFICIENT_MODELS"
