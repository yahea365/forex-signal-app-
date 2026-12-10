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


from app.elia_ai_engine_v3 import Bar, _pullback_reclaim, _pip


def test_jpy_pair_uses_one_hundredth_quote_pip():
    assert _pip("USDJPY") == 0.01
    assert _pip("EURUSD") == 0.0001


def test_usdjpy_waits_without_verified_market_data():
    result = run_v3({"quotes": {}, "bars": {}, "dxy": {}, "news": {}})
    assert result["product_scope"] == ["EURUSD", "GBPUSD", "USDJPY"]
    assert result["symbols"]["USDJPY"]["signals"] == []
    assert result["symbols"]["USDJPY"]["data_readiness"]["state"] == "DATA_UNAVAILABLE"
    assert result["execution_enabled"] is False


from app.quant_lab.news.news_engine import NewsEngine
from biquote_calendar_client import _normalize
from news_signal_context_v1 import PAIR_CURRENCIES, PIP_SIZE


def test_japan_calendar_rows_normalize_to_jpy():
    row = _normalize({
        "id": "boj-rate", "countryCode": "JP", "name": "BoJ Policy Rate",
        "importance": "high", "timeMode": "exact",
        "time": "2026-12-11T00:00:00Z",
    })
    assert row["currency"] == "JPY"
    assert row["country_code"] == "JP"


def test_usdjpy_news_context_uses_quote_currency_and_jpy_pips():
    assert PAIR_CURRENCIES["USDJPY"] == {"USD": 1, "JPY": -1}
    assert PIP_SIZE["USDJPY"] == 0.01



def test_news_intelligence_maps_jpy_and_usd_events_to_usdjpy():
    engine = NewsEngine()
    snapshot = {"news": {"events": [
        {"currency": "JPY", "impact": "high", "timestamp": "2026-12-11T00:00:00Z"},
        {"currency": "USD", "impact": "high", "timestamp": "2026-12-11T00:00:00Z"},
        {"currency": "EUR", "impact": "high", "timestamp": "2026-12-11T00:00:00Z"},
    ]}}
    assert len(engine._events_for(snapshot, "USDJPY")) == 2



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
