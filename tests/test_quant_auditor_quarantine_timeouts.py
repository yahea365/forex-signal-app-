from app.elia_v3_adapter import _apply_pair_eligibility_guard
from app.quant_lab.meta_controller import apply_meta_controller


def _candidate():
    return {
        "engine": "SWING", "cycle": "SWING", "motor_id": "USDJPY-TREND",
        "direction": "BUY", "entry": 155.123, "stop_loss": 155.023,
        "take_profits": [155.223, 155.323, 155.423],
        "score": 4.0, "uncertainty": 0.1,
    }


def test_usdjpy_candidate_is_quarantined_before_meta_acceptance():
    signal = _candidate()
    _apply_pair_eligibility_guard(signal, "USDJPY")
    symbols = {"USDJPY": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1_800_000_000_000, prior_signals={})
    decision = result["decisions"][0]
    assert decision["decision"] == "REJECTED"
    assert "USDJPY_CALCULATION_QUARANTINE" in decision["reason_codes"]
    assert symbols["USDJPY"]["signals"] == []
    assert signal["usd_jpy_eligibility"]["state"] == "QUARANTINED"
    assert result["execution_enabled"] is False


def test_usdjpy_guard_does_not_change_eurusd_or_gbpusd_candidates():
    for symbol in ("EURUSD", "GBPUSD"):
        signal = _candidate()
        _apply_pair_eligibility_guard(signal, symbol)
        assert "governance" not in signal
        assert "usd_jpy_eligibility" not in signal


def test_cycle_timeout_normalization_is_independent_for_three_horizons():
    from app.elia_v3_adapter import _cycle_timeout_for_signal
    assert _cycle_timeout_for_signal({"cycle": "SCALP"}) == ("SCALP", 90)
    assert _cycle_timeout_for_signal({"engine": "CORE-SWING"}) == ("SWING", 2880)
    assert _cycle_timeout_for_signal({"cycle": "MULTI_DAY"}) == ("MULTI_DAY", 10080)


def test_auditor_dashboard_shows_independent_meta_and_engine_performance():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    html = (root / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    js = (root / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert "ELIA SIGNAL AUDITOR" in html
    assert "تضمین یا دقت اثبات‌شده نیست" in html
    assert "meta_controller_performance" in js
    assert "عملکرد مستقل موتور و چرخه" in js



def test_valid_usdjpy_quote_and_three_decimal_levels_pass_calculation_audit():
    signal = _candidate()
    now_ms = 1_800_000_000_000
    quote = {
        "bid": 155.123, "ask": 155.133, "ts": now_ms - 1_000,
        "source": "BiQuote:test-provider",
    }
    _apply_pair_eligibility_guard(signal, "USDJPY", quote, now_ms)
    assert signal["usd_jpy_calculation_audit"]["state"] == "PASSED"
    assert signal["usd_jpy_calculation_audit"]["pip_size"] == 0.01
    assert signal["usd_jpy_calculation_audit"]["price_decimals"] == 3
    assert signal["usd_jpy_eligibility"]["state"] == "ELIGIBLE_FOR_META_REVIEW"
    assert signal["usd_jpy_eligibility"]["accepted_for_signal_history"] is True
    assert "USDJPY_CALCULATION_QUARANTINE" not in signal["governance"]["warnings"]

    result = apply_meta_controller(
        {"USDJPY": {"signals": [signal]}}, {"quotes": {"USDJPY": quote}},
        now_ms, prior_signals={},
    )
    decision = result["decisions"][0]
    assert decision["decision"] != "REJECTED"
    assert "USDJPY_CALCULATION_QUARANTINE" not in decision["reason_codes"]
    assert result["execution_enabled"] is False


def test_usdjpy_calculation_audit_rejects_stale_quote_and_wrong_price_order():
    now_ms = 1_800_000_000_000
    stale = _candidate()
    _apply_pair_eligibility_guard(stale, "USDJPY", {
        "bid": 155.123, "ask": 155.133, "ts": now_ms - 91_000,
        "source": "BiQuote:test-provider",
    }, now_ms)
    assert stale["usd_jpy_calculation_audit"]["state"] == "FAILED"
    assert "STALE_OR_FUTURE_QUOTE" in stale["usd_jpy_calculation_audit"]["errors"]

    inverted = _candidate()
    inverted["take_profits"] = [155.023, 155.323, 155.423]
    _apply_pair_eligibility_guard(inverted, "USDJPY", {
        "bid": 155.123, "ask": 155.133, "ts": now_ms - 1_000,
        "source": "BiQuote:test-provider",
    }, now_ms)
    assert inverted["usd_jpy_calculation_audit"]["state"] == "FAILED"
    assert "USDJPY_CALCULATION_QUARANTINE" in inverted["governance"]["warnings"]


def test_quant_manual_scan_budget_isolated_from_signal_engines(monkeypatch):
    from fastapi.testclient import TestClient
    from app.quant_lab import api
    from app.request_throttle import SlidingWindowLimiter

    now = [1000.0]
    monkeypatch.setattr(api, "_manual_scan_limiter",
                        SlidingWindowLimiter(max_keys=8, clock=lambda: now[0]))
    monkeypatch.setattr(api, "_market_cache", {
        "snapshot": {"bars": {"EURUSD": {"M5": [{"close": 1.1}]}}},
    })
    monkeypatch.setattr(api, "_auto_signal_cache", {"state": "WAITING", "analysis": None})

    async def fake_analysis(snapshot, force=False):
        api._auto_signal_cache.update({
            "state": "READY",
            "analysis": {"symbols": {}, "execution_enabled": False},
        })

    monkeypatch.setattr(api, "_run_automatic_analysis", fake_analysis)
    client = TestClient(api.app)

    for _ in range(4):
        response = client.post("/api/quant/scan-now")
        assert response.status_code == 200
        assert response.json()["execution_enabled"] is False

    blocked = client.post("/api/quant/scan-now")
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert "چرخه خودکار همچنان فعال است" in blocked.json()["detail"]

    now[0] += 61
    assert client.post("/api/quant/scan-now").status_code == 200
    assert api._SCALP_ENGINE is not None
    assert api._SCALP_TRACKER is not None
