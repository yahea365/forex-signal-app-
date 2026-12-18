import json
import time
import pytest

from workspace_agent.signal_sink import SignalSinkError, fetch_elia_quant_signals


class Response:
    status = 200
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, n=-1): return json.dumps(self.payload).encode("utf-8")


def payload():
    now=int(time.time()*1000)
    return {"updated_at_ms":now,"state":"READY","source":"ELIA QUANT automatic eight-core analysis",
        "summary":{"signals":1,"waiting":11},"execution_enabled":False,
        "symbols":{"USDJPY":{"signals":[
            {"signal_id":"v4:usdjpy-scalp-001","engine":"SCALP","direction":"BUY",
             "entry":155.0,"stop_loss":154.8,"take_profits":[155.2,155.4],"score":4.3,
             "meta_decision":{"state":"ACTIVE","reason_codes":["META_ACTIVE"]},
             "execution_enabled":False},
            {"signal_id":"watch-only","engine":"SWING","direction":"SELL","entry":155.0,
             "stop_loss":155.2,"take_profits":[154.8],"meta_decision":{"state":"WATCHLIST"},
             "execution_enabled":False},
            {"signal_id":"bad-geometry","engine":"SCALP","direction":"BUY","entry":155.0,
             "stop_loss":154.8,"take_profits":[154.9],"meta_decision":{"state":"ACTIVE"},
             "execution_enabled":False},
            {"signal_id":"missing-meta","engine":"SCALP","direction":"BUY","entry":155.0,
             "stop_loss":154.8,"take_profits":[155.2],"execution_enabled":False},
            {"signal_id":"forming-no-levels","engine":"REVERSAL","direction":"BUY",
             "meta_decision":{"state":"RESEARCH_ONLY"},"execution_enabled":False},
        ]}}}


def test_signal_reader_uses_scoped_get_route_and_returns_demo_tiers():
    seen=[]
    def opener(req,timeout):
        seen.append((req.full_url,req.get_method(),req.get_header("X-elia-research-agent"),req.data))
        return Response(payload())
    result=fetch_elia_quant_signals("https://elia-quant.example/api/quant/research-agent/signals",
        "scoped-secret",opener=opener)
    assert result["execution_enabled"] is False
    assert result["summary"]["signals"]==1
    assert result["audit"]["new_signal_events"]==3
    assert result["signal_cards"][0]["signal_id"]=="v4:usdjpy-scalp-001"
    assert result["signal_cards"][0]["horizon"]=="SCALP"
    assert result["signal_cards"][0]["tier"]=="STRONG"
    assert result["signal_cards"][0]["tier_index"]==1
    assert result["signal_cards"][1]["signal_id"]=="watch-only"
    assert result["signal_cards"][1]["tier"]=="VALID"
    assert result["signal_cards"][1]["tier_index"]==2
    assert result["signal_cards"][2]["signal_id"]=="forming-no-levels"
    assert result["signal_cards"][2]["tier"]=="FORMING"
    assert result["signal_cards"][2]["entry"] is None
    assert seen==[("https://elia-quant.example/api/quant/research-agent/signals","GET","scoped-secret",None)]


@pytest.mark.parametrize("url",[
    "http://elia-quant.example/api/quant/research-agent/signals",
    "https://elia-quant.example/api/research-agent/scan",
    "https://elia-quant.example/api/quant/research-agent/signals?admin=true",
    "https://user:pass@elia-quant.example/api/quant/research-agent/signals",
])
def test_signal_reader_rejects_non_exact_or_unsafe_urls(url):
    with pytest.raises(ValueError):
        fetch_elia_quant_signals(url,"secret",opener=lambda *a,**k:Response(payload()))


def test_signal_reader_rejects_response_that_claims_execution_enabled():
    data=payload(); data["execution_enabled"]=True
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals("https://elia-quant.example/api/quant/research-agent/signals",
            "secret",opener=lambda *a,**k:Response(data))


def test_signal_reader_rejects_missing_signal_contract():
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals("https://elia-quant.example/api/quant/research-agent/signals",
            "secret",opener=lambda *a,**k:Response({"execution_enabled":False,"summary":{}}))


def test_signal_reader_keeps_watchlist_but_drops_bad_geometry_and_missing_meta():
    result=fetch_elia_quant_signals("https://elia-quant.example/api/quant/research-agent/signals",
        "secret",opener=lambda *a,**k:Response(payload()))
    assert len(result["signal_cards"])==3
    assert {x["signal_id"] for x in result["signal_cards"]}=={"v4:usdjpy-scalp-001","watch-only","forming-no-levels"}


def test_signal_reader_accepts_at_most_three_targets():
    data=payload()
    data["symbols"]["USDJPY"]["signals"][0]["take_profits"]=[155.2,155.4,155.6]
    result=fetch_elia_quant_signals("https://elia-quant.example/api/quant/research-agent/signals",
        "secret",opener=lambda *a,**k:Response(data))
    assert len(result["signal_cards"])==3
    active=next(x for x in result["signal_cards"] if x["signal_id"]=="v4:usdjpy-scalp-001")
    assert len(active["take_profits"])==3

    data=payload()
    data["symbols"]["USDJPY"]["signals"][0]["take_profits"]=[155.2,155.4,155.6,155.8]
    result=fetch_elia_quant_signals("https://elia-quant.example/api/quant/research-agent/signals",
        "secret",opener=lambda *a,**k:Response(data))
    assert {x["signal_id"] for x in result["signal_cards"]}=={"watch-only","forming-no-levels"}


def test_signal_reader_rejects_stale_or_future_result():
    data=payload(); data["updated_at_ms"]=int(time.time()*1000)-600_000
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals("https://elia-quant.example/api/quant/research-agent/signals",
            "secret",opener=lambda *a,**k:Response(data))
    data["updated_at_ms"]=int(time.time()*1000)+600_000
    with pytest.raises(SignalSinkError):
        fetch_elia_quant_signals("https://elia-quant.example/api/quant/research-agent/signals",
            "secret",opener=lambda *a,**k:Response(data))


def test_signal_reader_maps_meta_accepted_to_review_only_valid_tier():
    data = payload()
    data["symbols"]["USDJPY"]["signals"].append({
        "signal_id": "accepted-review-only",
        "engine": "SWING",
        "direction": "BUY",
        "entry": 155.0,
        "stop_loss": 154.8,
        "take_profits": [155.2, 155.4],
        "meta_decision": {"state": "ACCEPTED", "reason_codes": [], "execution_enabled": False},
        "execution_enabled": False,
    })
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "secret",
        opener=lambda *a, **k: Response(data),
    )
    accepted = next(x for x in result["signal_cards"] if x["signal_id"] == "accepted-review-only")
    assert accepted["tier"] == "VALID"
    assert accepted["tier_index"] == 2
    assert accepted["execution_enabled"] is False
    assert accepted["meta_state"] == "READY_FOR_TEAM_REVIEW"


def test_signal_reader_does_not_promote_accepted_candidate_with_incomplete_levels():
    data = payload()
    data["symbols"]["USDJPY"]["signals"].append({
        "signal_id": "accepted-without-levels",
        "engine": "SWING",
        "direction": "BUY",
        "entry": 155.0,
        "meta_decision": {"state": "ACCEPTED", "reason_codes": [], "execution_enabled": False},
        "execution_enabled": False,
    })
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "secret",
        opener=lambda *a, **k: Response(data),
    )
    assert "accepted-without-levels" not in {x["signal_id"] for x in result["signal_cards"]}


def test_signal_reader_keeps_advisory_only_review_candidate_visible():
    data = payload()
    data["symbols"]["USDJPY"]["signals"].append({
        "signal_id": "news-advisory-review",
        "engine": "SCALP",
        "direction": "BUY",
        "entry": 155.0,
        "stop_loss": 154.8,
        "take_profits": [155.2, 155.4],
        "meta_decision": {
            "state": "REVIEW",
            "reason_codes": ["UNRESOLVED_HIGH_IMPACT_RELEASE", "STRONG_MTF_OPPOSITION"],
            "execution_enabled": False,
        },
        "execution_enabled": False,
    })
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "secret",
        opener=lambda *a, **k: Response(data),
    )
    review = next(x for x in result["signal_cards"] if x["signal_id"] == "news-advisory-review")
    assert review["tier"] == "VALID"
    assert review["meta_state"] == "READY_FOR_TEAM_REVIEW"
    assert set(review["reason_codes"]) == {"UNRESOLVED_HIGH_IMPACT_RELEASE", "STRONG_MTF_OPPOSITION"}


def test_signal_reader_does_not_promote_non_advisory_review_candidate():
    data = payload()
    data["symbols"]["USDJPY"]["signals"].append({
        "signal_id": "uncertainty-review",
        "engine": "SCALP",
        "direction": "BUY",
        "entry": 155.0,
        "stop_loss": 154.8,
        "take_profits": [155.2, 155.4],
        "meta_decision": {
            "state": "REVIEW",
            "reason_codes": ["HIGH_MODEL_UNCERTAINTY_REVIEW"],
            "execution_enabled": False,
        },
        "execution_enabled": False,
    })
    result = fetch_elia_quant_signals(
        "https://elia-quant.example/api/quant/research-agent/signals",
        "secret",
        opener=lambda *a, **k: Response(data),
    )
    assert "uncertainty-review" not in {x["signal_id"] for x in result["signal_cards"]}
