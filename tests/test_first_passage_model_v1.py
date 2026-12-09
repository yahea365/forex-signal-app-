from types import SimpleNamespace as Bar
from app.first_passage_model_v1 import first_passage_forecast


def bars(n=500, step=0.0001, width=0.00015):
    out=[]; p=1.1
    for i in range(n):
        d = step if (i // 20) % 2 == 0 else -step
        c=p+d
        out.append(Bar(open=p, high=max(p,c)+width, low=min(p,c)-width, close=c))
        p=c
    return out


def test_short_history_fails_closed():
    r=first_passage_forecast(bars(30))
    assert r["state"]=="UNKNOWN"
    assert r["trade_signal"] is False


def test_forecast_uses_purged_analogue_samples_and_never_claims_calibration():
    r=first_passage_forecast(bars(), horizon_bars=12, min_neighbors=10,
                             neighbors=30, lookback_samples=300)
    assert r["state"] in ("ANALOGUE_FORECAST_READY","LOW_SAMPLE")
    assert r["calibrated"] is False
    assert r["trade_signal"] is False
    if r["state"]=="ANALOGUE_FORECAST_READY":
        p=r["probability_estimates"]
        assert abs(sum(p.values())-1.0)<1e-9
        assert r["embargo_bars"]>=12


def test_invalid_ohlc_fails_closed():
    data=bars()
    data[-1]=Bar(open=1.1,high=1.0,low=1.2,close=1.1)
    assert first_passage_forecast(data)["state"]=="UNKNOWN"


def test_invalid_embargo_rejected():
    import pytest
    with pytest.raises(ValueError):
        first_passage_forecast(bars(),horizon_bars=12,embargo_bars=2)


def test_historical_features_ignore_bars_after_feature_timestamp():
    from app.first_passage_model_v1 import _features, _rows
    data=bars(120)
    end=90
    before=_features(_rows(data),end)
    # Append extreme future bars: a feature known at 'end' must not change.
    future=list(data)
    p=future[-1].close
    for _ in range(10):
        future.append(Bar(open=p,high=p+0.02,low=p-0.02,close=p+0.01))
        p += 0.01
    after=_features(_rows(future),end)
    assert before==after
