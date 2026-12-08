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
