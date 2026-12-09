from app.elia_v3_adapter import run_v3

def test_v3_missing_snapshot_fails_closed():
    result = run_v3(None)
    assert result["status"] == "WAIT"
    assert result["execution_enabled"] is False
    assert result["symbols"] == {}

def test_v3_empty_snapshot_has_no_signals():
    result = run_v3({"quotes": {}, "bars": {}, "dxy": {}, "news": {}})
    assert result["status"] == "WAIT"
    assert result["execution_enabled"] is False
    assert set(result["symbols"]) == {"EURUSD", "GBPUSD"}
    assert all(not x["signals"] for x in result["symbols"].values())

from app.elia_ai_engine_v3 import Bar, MarketSnapshot, Signal, _engine_diagnostics, analyze, market_regime

def test_market_regime_detects_clean_directional_move():
    bars = [Bar(str(i), 1.0+i*0.001, 1.001+i*0.001,
                0.999+i*0.001, 1.0+i*0.001) for i in range(50)]
    regime = market_regime(bars)
    assert regime["state"] == "TREND_UP"
    assert regime["efficiency"] > 0.9

def test_market_regime_requires_enough_closed_bars():
    bars = [Bar(str(i), 1.0, 1.001, 0.999, 1.0) for i in range(20)]
    assert market_regime(bars)["state"] == "UNKNOWN"

from app.elia_ai_engine_v3 import _adx, _rsi

def test_wilder_rsi_handles_monotonic_and_flat_series():
    up = [Bar(str(i), 1+i*0.001, 1.001+i*0.001,
               0.999+i*0.001, 1+i*0.001) for i in range(40)]
    flat = [Bar(str(i), 1.0, 1.001, 0.999, 1.0) for i in range(40)]
    assert _rsi(up) == 100.0
    assert _rsi(flat) == 50.0

def test_wilder_adx_is_high_for_clean_directional_market():
    up = [Bar(str(i), 1+i*0.001, 1.001+i*0.001,
              0.999+i*0.001, 1+i*0.001) for i in range(60)]
    assert _adx(up) > 20.0

def test_wilder_adx_is_zero_when_history_is_too_short():
    bars = [Bar(str(i), 1.0, 1.001, 0.999, 1.0) for i in range(20)]
    assert _adx(bars) == 0.0


def test_v4_adapter_exposes_four_engines_and_predictive_brain():
    result = run_v3({"quotes": {}, "bars": {}, "dxy": {}, "news": {}})
    assert result["engine_version"] == "v4.0"
    assert result["summary"]["waiting"] == 8
    for symbol in ("EURUSD", "GBPUSD"):
        analysis = result["symbols"][symbol]
        assert "predictive_brain" in analysis
        assert analysis["predictive_brain"]["direction"] == "WAIT"
        assert analysis["predictive_brain"]["probability"] is None


from app.elia_ai_engine_v3 import (
    MarketSnapshot, Bar, _engine_diagnostics, _post_news_impulse_direction, _pullback_resumption_trigger, _confirmed_macro_direction,
)

def test_news_timing_never_blanket_blocks_scalp_diagnostics():
    market = MarketSnapshot(symbol="EURUSD", bid=1.08, ask=1.0801,
                            event_minutes=0, news_event_age_minutes=4,
                            news_reaction_bias=None, dxy_bias=None)
    diagnostic = _engine_diagnostics(market)
    assert diagnostic["SCALP"]["status"] == "WAIT"
    assert diagnostic["SCALP"]["status"] != "BLOCKED"


def test_verified_post_news_m15_impulse_direction_uses_closed_m5_reaction():
    history = [
        Bar(str(i), 1.1000, 1.1001, 1.0999, 1.1000)
        for i in range(30)
    ]
    impulse = Bar("30", 1.1000, 1.10005, 1.09875, 1.0988)
    market = MarketSnapshot(
        symbol="EURUSD", bid=1.0988, ask=1.0989,
        m15=history + [impulse], news_event_age_minutes=8,
        news_reaction_bias=-1.0, news_event_name="US high impact release",
    )
    assert _post_news_impulse_direction(market) == -1


def test_post_news_impulse_is_not_inferred_without_measured_reaction():
    history = [
        Bar(str(i), 1.1000, 1.1001, 1.0999, 1.1000)
        for i in range(30)
    ]
    impulse = Bar("30", 1.1000, 1.10005, 1.09875, 1.0988)
    market = MarketSnapshot(
        symbol="EURUSD", bid=1.0988, ask=1.0989,
        m15=history + [impulse], news_event_age_minutes=8,
        news_reaction_bias=None, news_event_name="US high impact release",
    )
    assert _post_news_impulse_direction(market) == 0


def test_swing_sell_can_resume_after_h1_bullish_pullback_when_m15_breaks_down():
    bars = [
        Bar(str(i), 1.1000, 1.1002, 1.0998, 1.1000)
        for i in range(30)
    ]
    bars[-2] = Bar("28", 1.1000, 1.1002, 1.0998, 1.1001)
    bars[-1] = Bar("29", 1.1000, 1.1001, 1.0995, 1.0996)
    assert _pullback_resumption_trigger(bars, -1)


def test_swing_does_not_resume_on_unconfirmed_m15_pullback():
    bars = [
        Bar(str(i), 1.1000, 1.1002, 1.0998, 1.1000)
        for i in range(30)
    ]
    assert not _pullback_resumption_trigger(bars, -1)


def test_post_news_swing_direction_requires_dxy_surprise_and_m5_reaction_alignment():
    aligned = MarketSnapshot(
        symbol="EURUSD", bid=1.08, ask=1.0801,
        dxy_bias=-1.0, news_bias=-1.0, news_reaction_bias=-1.0,
    )
    mixed = MarketSnapshot(
        symbol="EURUSD", bid=1.08, ask=1.0801,
        dxy_bias=-1.0, news_bias=1.0, news_reaction_bias=-1.0,
    )
    incomplete = MarketSnapshot(
        symbol="EURUSD", bid=1.08, ask=1.0801,
        dxy_bias=-1.0, news_bias=-1.0, news_reaction_bias=None,
    )
    assert _confirmed_macro_direction(aligned) == -1
    assert _confirmed_macro_direction(mixed) == 0
    assert _confirmed_macro_direction(incomplete) == 0


def test_wait_diagnostics_expose_each_technical_core_gate():
    bars = [
        Bar(str(i), 1.0800, 1.0802, 1.0798, 1.0800)
        for i in range(80)
    ]
    market = MarketSnapshot(
        symbol="EURUSD", bid=1.0800, ask=1.08005,
        m5=bars, m15=bars, h1=bars, h4=bars, d1=bars,
        data_age_seconds=1.0, source="diagnostic-test",
    )
    diagnostic = _engine_diagnostics(market)
    assert set(diagnostic) == {"SCALP", "SWING", "MULTI_DAY", "REVERSAL"}
    assert "buy_sweep" in diagnostic["SCALP"]["facts"]
    assert "macro_override" in diagnostic["SWING"]["facts"]
    assert "extension_atr" in diagnostic["MULTI_DAY"]["facts"]
    assert "lower_wick_ratio" in diagnostic["REVERSAL"]["facts"]


def test_macro_opposition_warns_but_does_not_veto_valid_technical_signal(monkeypatch):
    import app.elia_ai_engine_v3 as engine
    signal = Signal(
        symbol="EURUSD", engine="SCALP", direction="BUY", score=2.5, entry=1.1000,
        stop_loss=1.0990, take_profits=[1.1015], expires_minutes=15,
        confidence_label="test", aligned_with_macro_trend=False,
        rationale=["local scalp trigger"], invalidation="test",
        alternative_scenario="test", cost_pips=0.5,
    )
    monkeypatch.setattr(engine, "_quality", lambda _s: (True, []))
    monkeypatch.setattr(engine, "scalp", lambda _s: signal)
    monkeypatch.setattr(engine, "swing", lambda _s: None)
    monkeypatch.setattr(engine, "multi_day", lambda _s: None)
    monkeypatch.setattr(engine, "reversal", lambda _s: None)
    monkeypatch.setattr(engine, "_engine_diagnostics", lambda _s: {
        name: {"status": "WAIT", "reasons": ["not triggered"], "facts": {}}
        for name in ("SCALP", "SWING", "MULTI_DAY", "REVERSAL")
    })
    monkeypatch.setattr(engine, "market_regime", lambda _bars: {"state": "TEST"})
    monkeypatch.setattr(engine, "predictive_brain", lambda *_args, **_kwargs: {"state": "WAIT"})
    monkeypatch.setattr(engine, "analyst_overlay", lambda *_args, **_kwargs: {})
    market = MarketSnapshot(symbol="EURUSD", bid=1.1, ask=1.10005, dxy_bias=-1.0)
    result = analyze(market)
    assert len(result["signals"]) == 1
    assert result["signals"][0]["direction"] == "BUY"
    assert result["signals"][0]["score"] == 2.377
    diagnostic = result["engine_diagnostics"]["SCALP"]
    assert diagnostic["status"] == "SIGNAL"
    assert any("ستاپ فنی مستقل حفظ شد" in reason
               for reason in result["signals"][0]["rationale"])


from app.elia_v3_adapter import _news_effect_overlay


def test_news_effect_overlay_uses_confirmed_m5_reaction_and_five_minute_window():
    event = {
        "currency": "USD", "event_at_ms": 1_000_000,
        "actual_forecast_available": True, "pair_bias": "negative",
        "reaction": {"status": "measured", "direction": "DOWN",
                     "change_pips": -2.4, "observed_candle_open_ms": 1_000_000},
    }
    confirmed_at = 1_300_000
    active = _news_effect_overlay(event, "EURUSD", confirmed_at + 60_000)
    assert active["active"] is True
    assert active["effect"] == "STRENGTHENING"
    assert active["currency"] == "USD"
    assert active["expires_at_ms"] == confirmed_at + 300_000
    expired = _news_effect_overlay(event, "EURUSD", confirmed_at + 300_000)
    assert expired["active"] is False
    assert expired["state"] == "EXPIRED"


def test_news_effect_overlay_fails_closed_when_actual_or_reaction_is_missing():
    event = {"currency": "USD", "event_at_ms": 1_000_000,
             "actual_forecast_available": False, "pair_bias": "negative",
             "reaction": {"status": "measured", "direction": "DOWN",
                          "observed_candle_open_ms": 1_000_000}}
    result = _news_effect_overlay(event, "EURUSD", 1_400_000)
    assert result["active"] is False
    assert result["state"] == "UNVERIFIED"


def test_news_effect_overlay_marks_semantic_reaction_conflict_as_mixed():
    event = {"currency": "USD", "event_at_ms": 1_000_000,
             "actual_forecast_available": True, "pair_bias": "positive",
             "reaction": {"status": "measured", "direction": "DOWN",
                          "observed_candle_open_ms": 1_000_000}}
    result = _news_effect_overlay(event, "EURUSD", 1_400_000)
    assert result["active"] is True
    assert result["effect"] == "MIXED"
