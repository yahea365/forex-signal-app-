from app.elia_ai_engine_v3 import Bar, MarketSnapshot
from app.quant_lab.fx_moe_signals import (
    _weighted,
    enrich_fx_moe,
    causal_diagnostics,
    _horizon_filter_settings,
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
    d1 = _bars(140, start=1.0800, step=0.0012, frame_ms=24 * 3_600_000)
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
    assert diag["signals_added"] >= 2
    assert {item["engine"] for item in result["signals"]} >= {"SWING", "MULTI_DAY"}
    for signal in result["signals"]:
        assert signal["pip_size"] == 0.01
        assert signal["price_decimals"] == 3
        assert round(signal["entry"], 3) == signal["entry"]
        assert round(signal["stop_loss"], 3) == signal["stop_loss"]
        assert all(round(x, 3) == x for x in signal["take_profits"])
        assert signal["cost_pips"] == 1.0
        assert signal["execution_enabled"] is False


def test_d1_opposition_is_advisory_when_h1_h4_and_structure_break_confirm(monkeypatch):
    from types import SimpleNamespace
    import app.quant_lab.fx_moe_signals as module
    scores = iter([
        {"available": True, "score": 0.50},
        {"available": True, "score": 0.45},
        {"available": True, "score": -0.90},
    ])
    monkeypatch.setattr(module, "_trend_expert", lambda bars: next(scores))
    h1 = [SimpleNamespace(high=1.1000, low=1.0900, close=1.0950) for _ in range(13)]
    h1.append(SimpleNamespace(high=1.1120, low=1.1000, close=1.1110))
    result = module._swing_reversal_confirmation(
        SimpleNamespace(h1=h1, h4=[], d1=[]), "BUY"
    )
    assert result["checks"]["d1_strongly_opposed"] is True
    assert result["confirmed"] is True
    assert "D1_STRONGLY_OPPOSED" in result["advisory_warnings"]
    assert all("D1" not in requirement for requirement in result["required"])


def test_swing_and_multi_day_filters_are_independently_tunable_and_scalp_is_untouched(monkeypatch):
    from app.quant_lab.fx_moe_signals import _horizon_filter_settings
    assert _horizon_filter_settings("SWING") == {"min_bars": 30, "score_min": 0.10}
    assert _horizon_filter_settings("MULTI_DAY") == {"min_bars": 30, "score_min": 0.10}
    monkeypatch.setenv("ELIA_QUANT_SWING_MIN_BARS", "42")
    monkeypatch.setenv("ELIA_QUANT_SWING_SCORE_MIN", "0.24")
    monkeypatch.setenv("ELIA_QUANT_MULTI_DAY_MIN_BARS", "30")
    monkeypatch.setenv("ELIA_QUANT_MULTI_DAY_SCORE_MIN", "0.04")
    assert _horizon_filter_settings("SWING") == {"min_bars": 42, "score_min": 0.24}
    assert _horizon_filter_settings("MULTI_DAY") == {"min_bars": 30, "score_min": 0.04}
    # The helper rejects SCALP by design: its production filter chain is unchanged.
    import pytest
    with pytest.raises(ValueError):
        _horizon_filter_settings("SCALP")
