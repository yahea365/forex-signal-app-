from fastapi.testclient import TestClient
from app.quant_lab.api import app


def test_ledger_routes_are_registered_and_require_key(monkeypatch, tmp_path):
    monkeypatch.setenv("ELIA_QUANT_LEDGER_KEY","test-secret")
    monkeypatch.setenv("ELIA_QUANT_LEDGER_DB",str(tmp_path/"api-ledger.sqlite"))
    client=TestClient(app)
    payload={"payload":{"symbol":"EURUSD","cycle":"SCALP","horizon":"15m",
        "reference_price":1.08,
        "probabilities":{"DOWN":0.2,"FLAT":0.3,"UP":0.5},
        "spread_pips":0.8,"slippage_pips":0.2}}
    denied=client.post("/api/quant/ledger/record",json=payload)
    assert denied.status_code==401
    allowed=client.post("/api/quant/ledger/record",json=payload,
                        headers={"X-Elia-Ledger-Key":"test-secret"})
    assert allowed.status_code==200
    assert allowed.json()["state"]=="RECORDED"
    metrics=client.get("/api/quant/ledger/metrics",
                       headers={"X-Elia-Ledger-Key":"test-secret"})
    assert metrics.status_code==200
    assert metrics.json()["recorded"]==1


def test_model_inference_fails_closed_without_reviewed_artifacts(monkeypatch):
    monkeypatch.delenv("ELIA_QUANT_MODEL_DIR",raising=False)
    client=TestClient(app)
    response=client.post("/api/quant/models/predict",json={
        "snapshot":{},"symbol":"EURUSD","cycle":"SCALP"})
    assert response.status_code==503


def test_quant_dashboard_assets_and_diagnostics_are_served():
    client=TestClient(app)
    page=client.get("/")
    assert page.status_code==200
    assert "ELIA QUANT" in page.text
    script=client.get("/static/quant.js")
    assert script.status_code==200
    assert "loadLatestAutomaticSignals" in script.text
    assert "تاریخ و ساعت ارائه" in script.text
    assert "runEight" not in script.text
    assert "snapshotInput" not in page.text
    assert "snapshotFile" not in page.text
    diagnostics=client.get("/api/quant/diagnostics")
    assert diagnostics.status_code==200
    data=diagnostics.json()
    assert data["service"]=="ELIA_QUANT"
    assert data["execution_enabled"] is False
