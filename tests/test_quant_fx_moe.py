from app.elia_ai_engine_v3 import Bar, MarketSnapshot
from app.quant_lab.fx_moe_signals import (
    _risk_plan,
    _weighted,
    enrich_fx_moe,
    causal_diagnostics,
)


def _bars(count=140, start=1.0800, step=0.00012, frame_ms=3_600_000):
    rows = []
    price = start
    for i in range(count):
        close = price + step
        rows.append(Bar(
            time=str((i + 1) * frame_ms),
            open=price,
            high=max(price, close) + 0.00008,
            low=min(price, close) - 0.00008,
            close=close,
            volume=None,
        ))
        price = close
    return rows




def _bounded_daily_trend_bars():
    # A sustained prior trend followed by a tighter, still-positive daily structure.
    rows = _bars(120, start=1.0800, step=0.0012, frame_ms=24 * 3_600_000)
    price = rows[-1].close
    for _ in range(20):
        close = price + 0.00003
        rows.append(Bar(
            time=str((len(rows) + 1) * 24 * 3_600_000),
            open=price, high=close + 0.00025,
            low=price - 0.00025, close=close, volume=None,
        ))
        price = close
    return rows


def test_weighted_experts_do_not_require_unanimity():
    experts = {
        "trend": {"available": True, "score": 0.9},
        "mean_reversion": {"available": True, "score": 0.2},
        "volume": {"available": False, "score": None},
        "macro": {"available": True, "score": -0.35},
        "intermarket": {"available": False, "score": None},
    }
    weights = {"trend": .34, "mean_reversion": .13, "volume": .09,
               "macro": .24, "intermarket": .20}
    result = _weighted(experts, weights)
    assert result["score"] > 0
    assert result["active"] == ["trend", "mean_reversion", "macro"]
    assert result["coverage"] < 1.0
    assert result["epistemic_uncertainty"] > 0


def test_fx_moe_adds_swing_and_multi_day_for_supported_pair_without_strict_consensus():
    h1 = _bars(140, start=1.0800, step=0.00012)
    h4 = _bars(140, start=1.0800, step=0.0005, frame_ms=4 * 3_600_000)
    d1 = _bounded_daily_trend_bars()
    market = MarketSnapshot(
        symbol="EURUSD", bid=1.10, ask=1.1001,
        h1=h1, h4=h4, d1=d1, dxy_bias=None,
        data_age_seconds=5, source="test",
    )
    result = {"signals": []}
    diag = enrich_fx_moe(market, result, {"now_ms": 10**15, "dxy": {"bars": []}}, {})
    added = {item["engine"] for item in result["signals"]}
    assert "SWING" in added
    assert "MULTI_DAY" in added
    assert diag["execution_enabled"] is False
    assert diag["meta_learner"]["training_status"] == "NO_REVIEWED_OUTCOME_FIT"
    for signal in result["signals"]:
        assert signal["source"] == "QUANT_FX_MOE"
        assert signal["entry"] > 0
        assert signal["stop_loss"] != signal["entry"]
        assert len(signal["take_profits"]) == 3


def test_fx_moe_rejects_symbols_outside_eurusd_and_gbpusd():
    market = MarketSnapshot(symbol="XAUUSD", bid=2000, ask=2000.1)
    result = {"signals": []}
    diag = enrich_fx_moe(market, result, {}, {})
    assert diag["state"] == "UNSUPPORTED_SYMBOL"
    assert result["signals"] == []


def test_volume_expert_is_not_fabricated_when_feed_has_no_volume():
    from app.quant_lab.fx_moe_signals import _volume_expert
    assert _volume_expert(_bars())["available"] is False


def test_causal_diagnostics_are_labeled_diagnostic_only_not_causality_proof():
    pair = _bars(90, step=0.0001)
    dxy = []
    price = 105.0
    for i in range(90):
        close = price - 0.01
        dxy.append({"ts": (i + 1) * 3_600_000, "close": close})
        price = close
    result = causal_diagnostics(pair, dxy)
    assert result["state"] == "DIAGNOSTIC_ONLY"
    assert "اثبات علت واقعی نیست" in result["interpretation"]



def test_usdjpy_fx_moe_uses_three_decimals_and_jpy_pip_costs():
    h1 = _bars(140, start=155.0, step=0.012)
    h4 = _bars(140, start=155.0, step=0.05, frame_ms=4*3_600_000)
    d1 = _bars(140, start=155.0, step=0.12, frame_ms=24*3_600_000)
    market = MarketSnapshot(
        symbol="USDJPY", bid=156.123, ask=156.133,
        h1=h1, h4=h4, d1=d1, dxy_bias=0.5,
        data_age_seconds=5, source="test",
    )
    result = {"signals": []}
    diag = enrich_fx_moe(market, result, {"now_ms": 1_800_000_000_000,
        "dxy": {"bars": []}}, {})
    assert "USDJPY" in diag["pair_scope"]
    assert diag["signals_added"] >= 1
    assert "SWING" in {item["engine"] for item in result["signals"]}
    # Wide D1 structure now adjusts the stop distance; it no longer suppresses MULTI_DAY.
    assert "MULTI_DAY" in {item["engine"] for item in result["signals"]}
    for signal in result["signals"]:
        assert signal["pip_size"] == 0.01
        assert signal["price_decimals"] == 3
        assert round(signal["entry"], 3) == signal["entry"]
        assert round(signal["stop_loss"], 3) == signal["stop_loss"]
        assert all(round(x, 3) == x for x in signal["take_profits"])
        assert signal["cost_pips"] == 1.0
        assert signal["execution_enabled"] is False


def test_multi_day_risk_bounds_structural_stop_without_rejecting_candidate():
    from types import SimpleNamespace
    bars = [SimpleNamespace(open=1.1000, high=1.1005, low=1.0995, close=1.1000)
            for _ in range(50)]
    # An old but still included 20-day structural low would require ~300 pips.
    bars[-20] = SimpleNamespace(open=1.1000, high=1.1005, low=1.0700, close=1.1000)
    risk = _risk_plan(bars, "BUY", holding=5, max_stop_atr=1.75)
    assert risk is not None
    assert risk["stop_distance"] <= risk["stop_cap_distance"]
    assert risk["required_stop_distance"] > risk["stop_cap_distance"]
    assert risk["stop_loss"] < risk["entry"]


def test_multi_day_risk_keeps_valid_stop_inside_two_daily_atr():
    from types import SimpleNamespace
    bars = [SimpleNamespace(open=1.1000, high=1.1005, low=1.0995, close=1.1000)
            for _ in range(50)]
    risk = _risk_plan(bars, "BUY", holding=5, max_stop_atr=1.75)
    assert risk is not None
    assert risk["stop_distance"] <= risk["stop_cap_distance"]
    assert risk["stop_cap_atr"] == 1.75



def test_multi_day_sell_stop_is_above_entry_and_bounded():
    from types import SimpleNamespace
    bars = [SimpleNamespace(open=1.1000, high=1.1005, low=1.0995, close=1.1000)
            for _ in range(50)]
    bars[-20] = SimpleNamespace(open=1.1000, high=1.1300, low=1.0995, close=1.1000)
    risk = _risk_plan(bars, "SELL", holding=5, max_stop_atr=1.75)
    assert risk is not None
    assert risk["stop_loss"] > risk["entry"]
    assert risk["stop_distance"] <= risk["stop_cap_distance"]
