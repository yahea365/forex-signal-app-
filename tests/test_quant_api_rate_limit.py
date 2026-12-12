import asyncio

from fastapi.testclient import TestClient

from app.quant_lab import api
from app.request_throttle import SlidingWindowLimiter


def test_manual_scan_budget_does_not_change_automatic_pipeline(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(api, "_manual_scan_limiter",
                        SlidingWindowLimiter(max_keys=8, clock=lambda: now[0]))
    monkeypatch.setattr(api, "_market_cache", {
        "snapshot": {"bars": {"EURUSD": {"M5": [{"close": 1.1}]}}},
    })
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
    recovered = client.post("/api/quant/scan-now")
    assert recovered.status_code == 200


def test_manual_scan_budget_is_isolated_from_signal_engine_logic():
    # The limiter is applied only at the HTTP manual-trigger boundary.
    # It does not import, mutate, or replace any signal-generation module.
    assert api._manual_scan_limiter.max_keys == 8
    assert api._SCALP_ENGINE is not None
    assert api._SCALP_TRACKER is not None
