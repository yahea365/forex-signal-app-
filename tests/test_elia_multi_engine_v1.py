from types import SimpleNamespace as Bar
from app.elia_multi_engine_v1 import elia_multi_engine_v1


def bars(n=180, drift=0.0001, width=0.00008):
    out=[]; p=1.1
    for i in range(n):
        d=drift * (1 if (i // 35) % 2 == 0 else -1)
        c=p+d
        out.append(Bar(open=p, high=max(p,c)+width, low=min(p,c)-width, close=c))
        p=c
    return out


def test_orchestrator_keeps_all_layers_separate_and_never_executes():
    data=bars()
    r=elia_multi_engine_v1({"M15":data,"H1":data,"H4":data,"D1":data},
                           first_passage_horizons={"M15":12})
    assert "scalp" in r["technical"]
    assert "multi_day" in r["technical"]
    assert "M15" in r["statistical_forecasts"]
    assert "M15" in r["regime_monitor"]
    assert r["contract"]["trade_execution"] is False
    assert r["contract"]["orders_sent"] == 0


def test_unverified_news_macro_and_indices_never_become_directional_evidence():
    data=bars()
    r=elia_multi_engine_v1({"H4":data,"D1":data},
        news_context={"items":[{"headline":"surprise"}]},
        macro_context={"source":"unknown","items":[{"actual":99}]},
        indices_context={"source":"test","as_of":"2026-12-09T00:00:00Z","verified":False})
    ctx=r["fundamental_context"]
    assert ctx["news"]["state"] == "UNVERIFIED"
    assert ctx["news"]["items"] == []
    assert ctx["macro"]["items"] == []
    assert r["contract"]["external_context_can_override_technical_bias"] is False


def test_missing_timeframes_fail_closed():
    r=elia_multi_engine_v1({}, first_passage_horizons={"M15":12})
    assert r["statistical_forecasts"]["M15"]["state"] == "UNKNOWN"
    assert r["regime_monitor"]["M15"]["state"] == "UNKNOWN"
    assert r["contract"]["trade_execution"] is False


def test_verified_context_requires_both_source_and_timestamp():
    data=bars()
    r=elia_multi_engine_v1({"H4":data,"D1":data},
        news_context={"source":"calendar-provider","as_of":"2026-12-09T08:00:00Z",
                      "verified":True,"items":[{"event":"CPI","currency":"USD"}]})
    assert r["fundamental_context"]["news"]["state"] == "AVAILABLE_VERIFIED"
    assert len(r["fundamental_context"]["news"]["items"]) == 1
