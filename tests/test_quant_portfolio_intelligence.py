import math

from app.quant_lab.portfolio_intelligence import (
    RegimeEngineRouter, VolatilityFilter, CorrelationBalancer,
    TradeManager, KellySizer, apply_regime_and_volatility,
)


def _bars(n=240, trend=0.0005, noise=0.0001, start=1.1):
    rows = []
    price = start
    for i in range(n):
        change = trend + (noise if i % 2 else -noise)
        nxt = price * (1 + change)
        rows.append({
            "ts": (i + 1) * 3_600_000,
            "open": price,
            "high": max(price, nxt) * 1.0002,
            "low": min(price, nxt) * 0.9998,
            "close": nxt,
        })
        price = nxt
    return rows


def test_regime_router_classifies_and_maps_real_signal_labels():
    router = RegimeEngineRouter()
    regime = router.classify(_bars())
    assert regime["regime"] in {"TREND_UP", "TREND_DOWN", "RANGE", "TRANSITION"}
    assert router.evaluate("SCALP", "RANGE")["eligible"] is True
    assert router.evaluate("REVERSAL", "TREND_UP")["eligible"] is False
    assert router.evaluate("UNRECOGNIZED_ENGINE", "RANGE")["eligible"] is True


def test_volatility_filter_reports_state_without_dropping_signal():
    rows = _bars()
    info = VolatilityFilter({"volatility": {"lookback_bars": 60}}).classify(rows)
    assert info["regime"] in {"DEAD", "NORMAL", "ELEVATED", "EXTREME", "UNKNOWN"}
    signal = {"engine": "SCALP", "governance": {"warnings": []}}
    result = VolatilityFilter().annotate(signal, info)
    assert result is signal
    assert "volatility_filter" in signal
    assert "execution_enabled" in signal["volatility_filter"]


def test_correlation_balancer_uses_signed_direction_exposure():
    base = _bars(n=130, trend=0.0, noise=0.001)
    same = []
    inverse = []
    for row in base:
        same.append(dict(row))
        inverse.append({**row, "close": 2.0 - row["close"],
                        "open": 2.0 - row["open"],
                        "high": 2.0 - row["low"],
                        "low": 2.0 - row["high"]})
    balancer = CorrelationBalancer({"risk": {"corr_lookback_bars": 60}})
    matrix = balancer.compute_matrix({"EURUSD": base, "GBPUSD": same, "USDJPY": inverse})
    assert matrix["EURUSD"]["GBPUSD"] > 0.99
    # Verify the documented 0.75-correlation example independently of the
    # perfectly correlated synthetic series above.
    result = balancer.size_multiplier(
        {"pair": "EURUSD", "direction": "SELL"},
        [{"pair": "GBPUSD", "direction": "SELL"}],
        {"EURUSD": {"GBPUSD": 0.75}}
    )
    assert math.isclose(result["multiplier"], math.sqrt(1.75 / 2.0), abs_tol=0.001)
    assert result["execution_enabled"] is False


def test_trade_manager_recommends_manual_scale_out_at_tp1():
    manager = TradeManager()
    result = manager.manage(
        {"direction": "BUY", "entry": 1.1, "sl": 1.09,
         "tps": [1.11, 1.12, 1.13], "tp_hits": 0},
        current_price=1.111, atr_current=0.001, regime="TREND_UP"
    )
    assert result["action"] == "SCALE_OUT_RECOMMENDATION"
    assert result["size_pct"] == 50.0
    assert result["execution_enabled"] is False


def test_kelly_requires_calibration_and_explicit_risk_limits():
    not_ready = KellySizer().size(0.7, 2.0, 0.2, 40)
    assert not_ready["state"] == "NOT_CALIBRATED"
    no_limits = KellySizer({"risk": {"base_risk_per_trade_pct": 0.25,
                                    "half_kelly_max_size_pct": 0.5}}).size(
        0.7, 2.0, 0.2, 120
    )
    assert no_limits["state"] == "HALF_KELLY_RESEARCH_ONLY"
    assert no_limits["risk_budget_pct"] > 0
    assert no_limits["execution_enabled"] is False


def test_regime_mismatch_is_annotation_not_candidate_deletion():
    result = {"signals": [{"engine": "REVERSAL", "cycle": "REVERSAL",
                           "direction": "BUY", "governance": {"warnings": []}}]}
    apply_regime_and_volatility(result, _bars())
    signal = result["signals"][0]
    assert "regime_routing" in signal
    assert signal["regime_routing"]["execution_enabled"] is False
    assert len(result["signals"]) == 1


def test_unknown_regime_does_not_watchlist_every_known_motor():
    router = RegimeEngineRouter()
    result = router.evaluate("CORE-SWING", "UNKNOWN")
    assert result["eligible"] is True
    assert result["state"] == "UNKNOWN_REGIME_FAIL_OPEN"


def test_trade_manager_recommends_tp3_full_exit():
    manager = TradeManager()
    result = manager.manage(
        {"direction": "BUY", "entry": 1.1, "sl": 1.1,
         "tps": [1.11, 1.12, 1.13], "tp_hits": 2},
        current_price=1.131, atr_current=0.001, regime="TREND_UP"
    )
    assert result["action"] == "CLOSE_REMAINING_RECOMMENDATION"
    assert result["reason"] == "TP3_FULL_EXIT"
    assert result["execution_enabled"] is False


def test_trade_manager_prioritizes_stop_protection():
    manager = TradeManager()
    result = manager.manage(
        {"direction": "BUY", "entry": 1.1, "sl": 1.09,
         "tps": [1.11, 1.12, 1.13], "tp_hits": 0},
        current_price=1.089, atr_current=0.001, regime="TREND_UP"
    )
    assert result["action"] == "EXIT_AT_STOP_RECOMMENDATION"
    assert result["execution_enabled"] is False



def test_multiday_open_signal_uses_its_seven_day_expiry(monkeypatch):
    import time
    from app.quant_lab import auto_signal_history
    from app.quant_lab.portfolio_intelligence import apply_correlation_and_trade_management

    now_ms = int(time.time() * 1000)
    monkeypatch.setattr(auto_signal_history, "list_signal_history", lambda limit=300: {
        "items": [{
            "id": "multi-day-open", "symbol": "EURUSD", "direction": "BUY",
            "entry": 1.1, "stop_loss": 1.09, "take_profits": [1.12, 1.14, 1.16],
            "status": "OPEN", "created_ms": now_ms - 48 * 3_600_000,
            "expires_minutes": 10080,
        }]
    })
    analysis = {"symbols": {"EURUSD": {"signals": []}}}
    snapshot = {"now_ms": now_ms, "quotes": {"EURUSD": {"bid": 1.1, "ask": 1.1001}},
                "bars": {}}
    result = apply_correlation_and_trade_management(analysis, snapshot)
    managed = result["open_position_management"][0]["management"]
    assert managed["action"] == "HOLD"
    assert managed["reason"] != "TIME_EXIT"
