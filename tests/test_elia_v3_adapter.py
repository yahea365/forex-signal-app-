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

from app.elia_ai_engine_v3 import Bar, market_regime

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


from app.elia_ai_engine_v3 import MarketSnapshot, _scalp_news_block_reason

def test_scalp_guard_blocks_thirty_minutes_before_high_impact_news():
    market = MarketSnapshot(symbol="EURUSD", bid=1.08, ask=1.0801, event_minutes=25)
    assert "۳۰ دقیقه پیش" in _scalp_news_block_reason(market)

def test_scalp_guard_blocks_immediate_post_release_window():
    market = MarketSnapshot(symbol="GBPUSD", bid=1.27, ask=1.2701, event_minutes=-8)
    assert "۱۵ دقیقه پس" in _scalp_news_block_reason(market)

def test_scalp_guard_requires_closed_m5_reaction_and_dxy_after_release():
    missing = MarketSnapshot(symbol="EURUSD", bid=1.08, ask=1.0801,
                             news_event_age_minutes=32, dxy_bias=None,
                             news_reaction_bias=1.0)
    assert "جهت معتبر DXY" in _scalp_news_block_reason(missing)
    confirmed = MarketSnapshot(symbol="EURUSD", bid=1.08, ask=1.0801,
                               news_event_age_minutes=32, dxy_bias=-0.7,
                               news_reaction_bias=1.0)
    assert _scalp_news_block_reason(confirmed) is None
