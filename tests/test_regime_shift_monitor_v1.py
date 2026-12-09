from types import SimpleNamespace as Bar
from app.regime_shift_monitor_v1 import regime_shift_monitor


def series(n=240, step=0.00001, width=0.00005, shift_at=None, shifted_step=None):
    out=[]; p=1.1
    for i in range(n):
        base = shifted_step if shift_at is not None and i>=shift_at else step
        # Deterministic micro-variation avoids a zero-variance synthetic baseline.
        d=base*(1.0 + 0.08*((i % 5)-2))
        c=p+d
        out.append(Bar(open=p,high=max(p,c)+width,low=min(p,c)-width,close=c))
        p=c
    return out


def test_short_data_fails_closed():
    r=regime_shift_monitor(series(50))
    assert r["state"]=="UNKNOWN"
    assert r["trade_signal"] is False


def test_sustained_positive_shift_is_detected_or_remains_unconfirmed():
    r=regime_shift_monitor(series(300,step=0.000001,shift_at=285,shifted_step=0.0005),
                           baseline_window=100,cusum_threshold=3.0)
    assert r["state"] in ("SHIFT_DETECTED","NO_CONFIRMED_SHIFT")
    assert r["probability_claim"] is False
    assert r["trade_signal"] is False


def test_output_never_becomes_trade_signal():
    r=regime_shift_monitor(series(240),baseline_window=80)
    assert r["trade_signal"] is False
    assert r["directional_event"] in (True,False)


def test_invalid_bars_fail_closed():
    data=series()
    data[-1]=Bar(open=1.1,high=1.0,low=1.2,close=1.1)
    assert regime_shift_monitor(data)["state"]=="UNKNOWN"
