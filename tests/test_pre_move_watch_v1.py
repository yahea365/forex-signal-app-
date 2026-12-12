from types import SimpleNamespace as Bar
from app.pre_move_watch_v1 import pre_move_watch


def build(n=100, step=0.00005, width=0.0001):
    out, p = [], 1.1
    for i in range(n):
        q = p + (step if i % 2 else -step)
        out.append(Bar(open=p, high=max(p, q)+width, low=min(p, q)-width, close=q))
        p = q
    return out


def test_short_data_fails_closed():
    assert pre_move_watch(build(20))["state"] == "UNKNOWN"


def test_invalid_spread_fails_closed():
    r = pre_move_watch(build(), spread_price=-0.1)
    assert r["state"] == "UNKNOWN" and r["reason"] == "INVALID_SPREAD"


def test_activity_and_direction_are_separate():
    r = pre_move_watch(build())
    assert r["tilt"] == "NEUTRAL"
    assert r["probability_claim"] is False
    assert "readiness_score" in r


def test_high_spread_blocks_watch():
    r = pre_move_watch(build(), spread_price=0.1)
    assert r["state"] == "WAIT_COST"
    assert r["tilt"] == "NEUTRAL"
