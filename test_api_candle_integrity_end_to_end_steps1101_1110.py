"""End-to-end API contract checks for independent eight-core scan validation."""
import time

from fastapi.testclient import TestClient
import app.api_server as api_server


def _valid_snapshot(now_ms: int):
    bars = {}
    for symbol in ("EURUSD", "GBPUSD"):
        bars[symbol] = {}
        for timeframe, interval in (("M5", 300_000), ("M15", 900_000), ("H1", 3_600_000)):
            bars[symbol][timeframe] = [
                {"ts": now_ms - interval, "open": 1.1, "high": 1.2, "low": 1.0, "close": 1.15},
                {"ts": now_ms, "open": 1.15, "high": 1.21, "low": 1.1, "close": 1.18},
            ]
    return {"bars": bars}


def test_candle_integrity_endpoint_waits_without_snapshot(monkeypatch):
    monkeypatch.setitem(api_server._state, "snapshot", None)
    response = TestClient(api_server.app).get("/api/candles/integrity")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "WAIT"
    assert payload["analysis_permitted"] is False
    assert payload["execution_enabled"] is False
    assert payload["orders_sent"] == 0


def test_candle_integrity_endpoint_passes_only_complete_valid_snapshot(monkeypatch):
    now_ms = int(time.time() * 1000)
    monkeypatch.setitem(api_server._state, "snapshot", _valid_snapshot(now_ms))
    response = TestClient(api_server.app).get("/api/candles/integrity")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "PASS"
    assert payload["analysis_permitted"] is True
    assert payload["execution_enabled"] is False
    assert payload["orders_sent"] == 0


def test_candle_integrity_endpoint_rejects_bad_snapshot_without_mutating_it(monkeypatch):
    now_ms = int(time.time() * 1000)
    snapshot = _valid_snapshot(now_ms)
    snapshot["bars"]["EURUSD"]["M5"][0]["ts"] = now_ms + 1
    original = repr(snapshot)
    monkeypatch.setitem(api_server._state, "snapshot", snapshot)
    response = TestClient(api_server.app).get("/api/candles/integrity")
    assert response.json()["status"] == "WAIT"
    assert repr(snapshot) == original
    assert response.json()["orders_sent"] == 0


def test_eight_core_engines_run_independently_when_global_candle_audit_waits(monkeypatch):
    called = {"value": False}

    def independent_scan(received):
        called["value"] = received is not None
        return {"status": "WAIT", "symbols": {}, "summary": {"signals": 0, "waiting": 8},
                "eight_core": {"core_count": 8}}

    monkeypatch.setattr(api_server, "run_v3", independent_scan)
    result = api_server._run_gated_scan({"bars": {}})
    assert result["summary"] == {"signals": 0, "waiting": 8}
    assert result["candle_integrity"]["status"] == "WAIT"
    assert called["value"] is True
    assert result["candle_integrity_is_global_veto"] is False


def test_eight_core_scan_runs_with_valid_global_candle_audit(monkeypatch):
    now_ms = int(time.time() * 1000)
    snapshot = _valid_snapshot(now_ms)
    called = {"value": False}

    def approved_scan(received):
        called["value"] = received is snapshot
        return {"status": "WAIT", "symbols": {}, "summary": {"signals": 0, "waiting": 8},
                "eight_core": {"core_count": 8}}

    monkeypatch.setattr(api_server, "run_v3", approved_scan)
    result = api_server._run_gated_scan(snapshot)
    assert called["value"] is True
    assert result["candle_integrity"]["status"] == "PASS"
    # The API boundary always preserves the no-execution contract.
    assert result["execution_enabled"] is False
