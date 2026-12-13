from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.quant_lab.elia98.router import build_status, router


def test_elia98_status_is_eight_engines_and_48_independent_wait_outputs():
    status = build_status()
    assert status["engine_count"] == 8
    assert status["output_count"] == 48
    assert len({engine["engine_id"] for engine in status["engines"]}) == 8
    assert all(item["state"] == "WAIT" for item in status["outputs"])
    assert all(item["trade_vote"] is False for item in status["outputs"])
    assert status["execution_enabled"] is False
    assert status["can_modify_elia_quant_signals"] is False


def test_elia98_router_exposes_only_read_only_get_status_and_page():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    response = client.get("/api/elia98/status")
    assert response.status_code == 200
    assert response.json()["module"] == "ELIA 98"
    assert client.post("/api/elia98/status").status_code == 405
    assert client.get("/elia98").status_code == 200
