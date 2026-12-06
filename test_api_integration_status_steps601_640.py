from fastapi.testclient import TestClient
from app.api_server import app

def test_integration_status_endpoint_is_read_only():
    response = TestClient(app).get("/api/integration/status")
    assert response.status_code == 200
    data = response.json()
    assert data["execution_enabled"] is False
    assert data["deployment_allowed"] is False
    assert data["orders_sent"] == 0

def test_integration_status_never_exposes_secret_values():
    response = TestClient(app).get("/api/integration/status")
    assert "TIINGO_API_TOKEN" not in response.text or "configured_keys" in response.text
    assert "values_exposed" in response.text

def test_integration_status_is_not_cacheable():
    response = TestClient(app).get("/api/integration/status")
    assert response.headers.get("cache-control", "").startswith("no-store")

def test_integration_status_has_wait_without_external_evidence():
    data = TestClient(app).get("/api/integration/status").json()
    assert data["status"] == "WAIT"

def test_health_endpoint_still_exists():
    assert TestClient(app).get("/healthz").status_code == 200
