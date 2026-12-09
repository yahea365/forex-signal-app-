"""Product integration checks for readiness diagnostics and scan lifecycle."""
import time
from pathlib import Path

from fastapi.testclient import TestClient
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import api_server

client = TestClient(api_server.app)


def setup_function():
    api_server._worker_stop.set()
    worker = api_server._worker_thread
    if worker and worker.is_alive():
        worker.join(timeout=1.0)
    api_server._state.update({
        "active": False, "snapshot": None, "last_scan": None,
        "history": [], "updated_at": None,
    })


def test_readiness_explains_quote_and_mode_specific_blockers(monkeypatch):
    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "local")
    now = int(time.time() * 1000)
    api_server._state["snapshot"] = {
        "quotes": {
            "EURUSD": {"bid": 1.08, "ask": 1.08020, "ts": now - 40_000, "source": "TEST"},
            "GBPUSD": {"bid": 1.27, "ask": 1.27005, "ts": now, "source": "TEST"},
        },
        "dxy": {}, "news": {}, "bars": {},
    }
    body = client.get("/api/readiness").json()
    eur = body["symbols"]["EURUSD"]
    gbp = body["symbols"]["GBPUSD"]
    assert eur["quote_ready"] is False
    assert any("۳۰ ثانیه" in reason for reason in eur["quote_blockers"])
    assert eur["scalp_ready"] is False and eur["swing_ready"] is False
    assert any(reason.startswith("M5:") for reason in eur["scalp_blockers"])
    assert any(reason.startswith("D1:") for reason in eur["swing_blockers"])
    assert gbp["quote_ready"] is True
    assert gbp["scalp_ready"] is False and gbp["swing_ready"] is False
    assert body["ready"] is False


def test_snapshot_to_scan_to_latest_and_audit_is_fail_closed(monkeypatch, tmp_path):
    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "integration.sqlite3"))
    now = int(time.time() * 1000)
    response = client.post("/api/market-snapshot", json={
        "quotes": {}, "dxy": {}, "news": {}, "bars": {},
    })
    assert response.status_code == 200 and response.json()["accepted"] is True
    api_server._state["active"] = True

    readiness = client.get("/api/readiness")
    assert readiness.status_code == 200 and readiness.json()["ready"] is False
    result = client.post("/api/scan/now")
    assert result.status_code == 200
    body = result.json()
    assert body["execution_enabled"] is False
    assert body["summary"] == {"signals": 0, "waiting": 8}
    for symbol in ("EURUSD", "GBPUSD"):
        for mode in ("SCALP", "SWING", "MULTI_DAY", "REVERSAL"):
            item = body["symbols"][symbol][mode]
            assert item["status"] in ("WAIT", "BLOCKED")
            assert item.get("reason")

    latest = client.get("/api/results/latest").json()
    assert latest["generated_at_ms"] == body["generated_at_ms"]
    scans = client.get("/api/scans?limit=5").json()
    assert scans["count"] == 1
    assert scans["items"][0]["waiting"] == 8
    assert client.get("/api/history?limit=5").json()["count"] == 0
    assert body.get("orders_sent", 0) == 0


def test_readiness_contract_and_dashboard_expose_specific_blockers():
    from product_contract import get_app_contract
    contract = get_app_contract()
    assert contract["contract_version"] == "1.8.0"
    assert contract["market_data_quality"]["readiness_includes_mode_specific_blockers"] is True
    html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert "x.scalp_blockers" in html
    assert "x.swing_blockers" in html
    assert "موانع اسکالپ" in html and "موانع سوئینگ" in html
