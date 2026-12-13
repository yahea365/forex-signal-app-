from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.quant_lab.elia98.router import build_status, router
from app.quant_lab.elia98.research_manifest import get_research_manifest


def test_elia98_status_is_eight_engines_and_48_independent_wait_outputs():
    status = build_status()
    assert status["engine_count"] == 8
    assert status["output_count"] == 48
    assert len({engine["engine_id"] for engine in status["engines"]}) == 8
    assert all(item["status"] == "WAIT" for item in status["outputs"])
    assert all(item["execution_enabled"] is False for item in status["outputs"])
    assert status["execution_enabled"] is False
    assert status["can_modify_elia_quant_signals"] is False


def test_research_manifest_preserves_audit_status_without_false_approval():
    manifest = get_research_manifest()
    assert manifest["research_scope"]["disciplinary_architecture"] == "5x12"
    assert manifest["research_scope"]["method_registry"] == "METHOD-001..METHOD-070"
    assert manifest["research_scope"]["method_matrix"] == "12x12"
    assert manifest["engine_policy"]["outputs_per_full_run"] == 48
    assert manifest["method_identity_ledger"]["METHOD-008..012"]["status"] == "UNRESOLVED"
    assert manifest["method_identity_ledger"]["METHOD-059"]["name"] == "Optimal Transport"
    assert manifest["additional_research_blocks"][-1]["status"] == "UNVERIFIED_NOT_AUDITED"
    assert manifest["audit_and_acceptance"]["test_inventory"]["experimentally_validated_tests_recorded"] == 0


def test_elia98_router_exposes_read_only_status_manifest_and_page():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    response = client.get("/api/elia98/status")
    assert response.status_code == 200
    assert response.json()["module"] == "ELIA 98"

    manifest = client.get("/api/elia98/research-manifest")
    assert manifest.status_code == 200
    assert manifest.json()["manifest_id"] == "ELIA98-RESEARCH-2026-12-13"

    assert client.post("/api/elia98/status").status_code == 405
    assert client.post("/api/elia98/research-manifest").status_code == 405
    assert client.get("/elia98").status_code == 200
