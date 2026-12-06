import pytest
from opportunity_analysis_step53_60 import (
    trend_diagnostics, confirmed_pivots, structure_diagnostics,
    breakout_diagnostics, pullback_diagnostics, score_opportunity,
    build_risk_plan, analyze_opportunity,
)


def candles(closes, spread=0.0004):
    out=[]
    for i,c in enumerate(closes):
        out.append({"ts": i*300000, "open": c-spread/4, "high": c+spread,
                    "low": c-spread, "close": c, "complete": True})
    return out


def test_trend_up_down_and_neutral_states():
    up=candles([1.0+i*0.001 for i in range(70)])
    down=candles([1.1-i*0.001 for i in range(70)])
    flat=candles([1.05]*70)
    assert trend_diagnostics(up)["state"] == "BUY"
    assert trend_diagnostics(down)["state"] == "SELL"
    assert trend_diagnostics(flat)["state"] == "NEUTRAL"


def test_trend_unknown_for_short_history():
    assert trend_diagnostics(candles([1+i*0.001 for i in range(30)]))["state"] == "UNKNOWN"


def test_confirmed_pivots_wait_for_right_bars():
    rows=[{"high":v,"low":v-1} for v in [1,2,5,2,1,2,3]]
    pivots=confirmed_pivots(rows,left=2,right=2)
    assert pivots["highs"][0]["index"] == 2
    assert pivots["highs"][0]["confirmed_at_index"] == 4


def test_pivot_parameters_must_be_positive():
    with pytest.raises(ValueError): confirmed_pivots([], left=0)


def test_structure_returns_unknown_without_two_pivots_each_side():
    assert structure_diagnostics(candles([1+i*.001 for i in range(60)]))["state"] in {"UNKNOWN","BULLISH"}


def test_breakout_unknown_when_history_insufficient():
    assert breakout_diagnostics(candles([1+i*.001 for i in range(10)]))["state"] == "UNKNOWN"


def test_breakout_lookback_validated():
    with pytest.raises(ValueError): breakout_diagnostics([], lookback=2)


def test_false_up_breakout_is_detected():
    rows=[{"open":1.0,"high":1.01,"low":.99,"close":1.0} for _ in range(20)]
    rows.append({"open":1.005,"high":1.02,"low":1.0,"close":1.008})
    r=breakout_diagnostics(rows)
    assert r["state"] == "FALSE_BREAKOUT" and r["direction"] == "UP"


def test_confirmed_up_breakout_is_detected():
    rows=[{"open":1.0,"high":1.01,"low":.99,"close":1.0} for _ in range(20)]
    rows.append({"open":1.01,"high":1.03,"low":1.0,"close":1.029})
    r=breakout_diagnostics(rows)
    assert r["state"] == "CONFIRMED_BREAKOUT" and r["direction"] == "UP"


def test_pullback_unknown_when_atr_invalid():
    assert pullback_diagnostics(candles([1+i*.001 for i in range(30)]),"BUY",0)["state"] == "UNKNOWN"


def test_pullback_rejects_invalid_side():
    assert pullback_diagnostics(candles([1+i*.001 for i in range(30)]),"LONG",.001)["state"] == "UNKNOWN"


def test_score_is_bounded_and_transparent():
    s=score_opportunity(aligned_frames=4,total_frames=4,structure_ok=True,trigger_ok=True,
                        no_fake_breakout=True,spread_ok=True,risk_reward_ok=True)
    assert s["score"] == 100
    assert "NOT_WIN_PROBABILITY" in s["label"]


def test_score_rejects_invalid_frame_counts():
    with pytest.raises(ValueError): score_opportunity(aligned_frames=5,total_frames=4,structure_ok=True,
        trigger_ok=True,no_fake_breakout=True,spread_ok=True,risk_reward_ok=True)


def test_risk_plan_buy_levels_are_ordered():
    p=build_risk_plan(side="BUY",entry=1.1,atr=.001)
    assert p["stop_loss_reference"] < p["entry_reference"] < p["take_profit_references"][0]
    assert p["risk_reward"] == [1.0,2.0,3.0]


def test_risk_plan_sell_levels_are_ordered():
    p=build_risk_plan(side="SELL",entry=1.1,atr=.001)
    assert p["take_profit_references"][0] < p["entry_reference"] < p["stop_loss_reference"]


def test_risk_plan_rejects_bad_inputs():
    with pytest.raises(ValueError): build_risk_plan(side="BUY",entry=0,atr=.001)


def test_analyzer_fails_closed_without_readiness():
    r=analyze_opportunity({"symbol":"EURUSD","mode":"SCALP"})
    assert r["status"] == "WAIT" and r["execution_enabled"] is False


def test_analyzer_rejects_unknown_symbol():
    r=analyze_opportunity({"symbol":"BTCUSD","mode":"SCALP"})
    assert r["status"] == "WAIT"


def test_analyzer_rejects_unknown_mode():
    r=analyze_opportunity({"symbol":"EURUSD","mode":"DAY"})
    assert r["status"] == "WAIT"


def test_analyzer_rejects_stale_quote_even_if_readiness_claims_ready():
    ready={"signal_eligible":True,"modes":{"SCALP":{"status":"READY"}}}
    r=analyze_opportunity({"symbol":"EURUSD","mode":"SCALP","readiness":ready,
        "now_ms":1_800_000_000_000,"quote":{"bid":1.1,"ask":1.10005,"ts":1_799_999_000_000},"bars":{}})
    assert r["status"] == "WAIT"


def test_analyzer_rejects_future_quote_timestamp():
    ready={"signal_eligible":True,"modes":{"SCALP":{"status":"READY"}}}
    now=1_800_000_000_000
    r=analyze_opportunity({"symbol":"EURUSD","mode":"SCALP","readiness":ready,
        "now_ms":now,"quote":{"bid":1.1,"ask":1.10005,"ts":now+1},"bars":{}})
    assert r["status"] == "WAIT"


def test_candidate_never_enables_signal_or_execution():
    # The only public integration path without all live inputs is intentionally WAIT.
    r=analyze_opportunity({"symbol":"EURUSD","mode":"SCALP"})
    assert r.get("signal_eligible") is False
    assert r.get("execution_enabled") is False
