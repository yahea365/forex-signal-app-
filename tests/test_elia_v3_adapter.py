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
    assert set(result["symbols"]) == {"EURUSD", "GBPUSD", "USDJPY"}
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
    for symbol in ("EURUSD", "GBPUSD", "USDJPY"):
        analysis = result["symbols"][symbol]
        assert "predictive_brain" in analysis
        assert analysis["predictive_brain"]["direction"] == "WAIT"
        assert analysis["predictive_brain"]["probability"] is None


from app.elia_ai_engine_v3 import Bar, _pullback_reclaim


def _uptrend_with_h1_pullback():
    bars=[]
    price=1.0800
    for i in range(90):
        op=price
        price += 0.00012
        bars.append(Bar(str(i),op,max(op,price)+0.00008,
                        min(op,price)-0.00008,price))
    # A five-bar retracement toward EMA20.
    for i in range(5):
        op=price
        price -= 0.00016
        bars.append(Bar(f"pb{i}",op,max(op,price)+0.00008,
                        min(op,price)-0.00008,price))
    # Closed bullish reclaim through the previous candle high.
    op=price-0.00004
    close=bars[-1].high+0.00005
    bars.append(Bar("reclaim",op,close+0.00004,op-0.00004,close))
    return bars


def test_swing_pullback_requires_ema20_touch_and_closed_reclaim():
    ok, detail = _pullback_reclaim(_uptrend_with_h1_pullback(), 1)
    assert ok is True
    assert detail["pullback_zone_touched"] is True
    assert detail["closed_candle_reclaim"] is True
    assert detail["rejection_or_structure_trigger"] is True


def test_swing_pullback_does_not_accept_breakout_without_retracement():
    bars=[]
    price=1.08
    for i in range(100):
        op=price
        price += 0.00015
        bars.append(Bar(str(i),op,price+0.00005,op-0.00005,price))
    ok, detail = _pullback_reclaim(bars, 1)
    assert ok is False
    assert detail["reason"] == "WAIT_FOR_PULLBACK_RECLAIM"



def test_eu_gu_overlay_is_exposed_as_research_only_without_operational_signal_injection():
    import time

    now = int(time.time() * 1000)
    intervals = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000,
                 "H4": 14_400_000, "D1": 86_400_000}
    bars = {}
    for symbol, start in (("EURUSD", 1.08), ("GBPUSD", 1.26), ("USDJPY", 150.0)):
        bars[symbol] = {}
        for tf, interval in intervals.items():
            rows = []
            price = start
            for i in range(100):
                ts = now - (100 - i) * interval
                close = price + (0.00012 if not symbol.endswith("JPY") else 0.012)
                rows.append({"ts": ts, "open": price,
                             "high": max(price, close) + (0.00008 if not symbol.endswith("JPY") else 0.008),
                             "low": min(price, close) - (0.00008 if not symbol.endswith("JPY") else 0.008),
                             "close": close, "complete": True, "volume": 100 + i})
                price = close
            bars[symbol][tf] = rows
    quotes = {
        "EURUSD": {"bid": 1.0919, "ask": 1.0920, "ts": now - 1000, "source": "test-feed"},
        "GBPUSD": {"bid": 1.2719, "ask": 1.2720, "ts": now - 1000, "source": "test-feed"},
        "USDJPY": {"bid": 150.1, "ask": 150.11, "ts": now - 1000, "source": "test-feed"},
    }
    result = run_v3({"quotes": quotes, "bars": bars, "dxy": {}, "news": {}})
    for symbol in ("EURUSD", "GBPUSD"):
        analysis = result["symbols"][symbol]
        assert "eu_gu_research_overlay" in analysis
        overlay = analysis["eu_gu_research_overlay"]
        assert overlay["execution_enabled"] is False
        assert all(candidate["status"] == "RESEARCH_ONLY" for candidate in overlay["signals"])
        assert not any(candidate.get("source") == "FX_PAIR_RESEARCH_OVERLAY"
                       for candidate in analysis["signals"])


def test_adapter_rejects_future_dated_pair_quotes():
    import time
    now = int(time.time() * 1000)
    snapshot = {
        "quotes": {
            "EURUSD": {"bid": 1.08, "ask": 1.0801, "ts": now + 60_000, "source": "test-feed"},
            "GBPUSD": {"bid": 1.26, "ask": 1.2601, "ts": now + 60_000, "source": "test-feed"},
            "USDJPY": {"bid": 150.0, "ask": 150.01, "ts": now + 60_000, "source": "test-feed"},
        },
        "bars": {}, "dxy": {}, "news": {},
    }
    result = run_v3(snapshot)
    for symbol in ("EURUSD", "GBPUSD"):
        analysis = result["symbols"][symbol]
        assert analysis["context"]["quote_age_seconds"] >= 1e9
        assert analysis["eu_gu_research_overlay"]["state"] == "WAIT"


def test_main_signal_engine_keeps_valid_setup_during_news_and_high_spread_as_advisories():
    from app.elia_ai_engine_v3 import Bar, MarketSnapshot, _quality, scalp
    bars = []
    price = 1.1000
    for i in range(50):
        op = price
        close = price + (0.00008 if i % 2 == 0 else -0.00007)
        bars.append(Bar(str(i), op, max(op, close) + .00008,
                        min(op, close) - .00008, close))
        price = close
    recent_low = min(x.low for x in bars[-8:-1])
    last_open = bars[-1].close
    last_close = last_open + .00015
    bars[-1] = Bar("last", last_open, last_close + .00005,
                   recent_low - .00015, last_close)
    snapshot = MarketSnapshot(
        "EURUSD", 1.1000, 1.1003, m5=bars, m15=bars,
        dxy_bias=.9, news_risk=.99, event_minutes=5,
        data_age_seconds=5, source="test-feed")
    ok, hard_errors = _quality(snapshot)
    assert ok is True
    assert hard_errors == []
    candidate = scalp(snapshot)
    assert candidate is not None
    assert set(candidate.governance["warnings"]) == {
        "UNRESOLVED_HIGH_IMPACT_RELEASE", "SPREAD_CONSUMES_RISK_BUDGET"}
    assert candidate.governance["risk_budget_multiplier"] == .5
    assert candidate.governance["execution_enabled"] is False



def test_usdjpy_sell_scalp_inverted_stop_is_repaired_before_eligibility_guard():
    from app.elia_v3_adapter import (
        _repair_usdjpy_directional_levels, _apply_pair_eligibility_guard,
    )
    signal = {
        "symbol": "USDJPY", "cycle": "SCALP", "direction": "SELL",
        "entry": 155.123, "stop_loss": 155.100,
        "take_profits": [155.150, 155.160],
        "execution_enabled": False,
    }
    _repair_usdjpy_directional_levels(signal, "USDJPY")
    assert signal["stop_loss"] > signal["entry"]
    assert signal["take_profits"][0] < signal["entry"]
    assert signal["take_profits"] == sorted(signal["take_profits"], reverse=True)
    assert signal["directional_level_repair"]["state"] == "REPAIRED"
    assert "USDJPY_DIRECTIONAL_LEVELS_REPAIRED" in signal["governance"]["warnings"]

    now = 1_800_000_000_000
    _apply_pair_eligibility_guard(signal, "USDJPY", {
        "bid": 155.123, "ask": 155.133, "ts": now - 1_000,
        "source": "validated-test-feed",
    }, now)
    assert signal["usd_jpy_calculation_audit"]["state"] == "PASSED"
    assert signal["usd_jpy_eligibility"]["state"] == "ELIGIBLE_FOR_META_REVIEW"
    assert signal["execution_enabled"] is False


def test_usdjpy_buy_inverted_stop_is_repaired_without_changing_direction():
    from app.elia_v3_adapter import _repair_usdjpy_directional_levels
    signal = {
        "cycle": "SCALP", "direction": "BUY", "entry": 155.123,
        "stop_loss": 155.150, "take_profits": [155.100, 155.090],
    }
    _repair_usdjpy_directional_levels(signal, "USDJPY")
    assert signal["direction"] == "BUY"
    assert signal["stop_loss"] < signal["entry"] < signal["take_profits"][0]
    assert signal["take_profits"] == sorted(signal["take_profits"])


def test_usdjpy_valid_sell_levels_are_not_changed():
    from app.elia_v3_adapter import _repair_usdjpy_directional_levels
    signal = {
        "cycle": "SCALP", "direction": "SELL", "entry": 155.123,
        "stop_loss": 155.153, "take_profits": [155.093, 155.083],
    }
    before = (signal["stop_loss"], list(signal["take_profits"]))
    _repair_usdjpy_directional_levels(signal, "USDJPY")
    assert (signal["stop_loss"], signal["take_profits"]) == before
    assert signal["directional_level_repair"]["state"] == "NOT_REQUIRED"
