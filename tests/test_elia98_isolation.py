from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.quant_lab.elia98.router import build_status, router
from app.quant_lab.elia98.research_manifest import get_research_manifest
from app.quant_lab.elia98.strategies import run_all_engines, ENGINES


def test_all_eight_engines_are_registered_and_48_outputs_exist():
    status = build_status()
    assert status["engine_count"] == 8
    assert status["output_count"] == 48
    assert status["active_engine_count"] == 8
    assert len({engine["engine_id"] for engine in status["engines"]}) == 8
    assert all(engine["enabled"] for engine in status["engines"])
    assert all(item["side"] == "WAIT" for item in status["outputs"])
    assert all(item["evaluated"] is False for item in status["outputs"])
    assert all(item["execution_enabled"] is False for item in status["outputs"])
    assert status["can_modify_elia_quant_signals"] is False


def test_invalid_snapshot_fails_closed_for_all_48_engine_horizon_outputs():
    outputs = run_all_engines({"data_valid": False})
    assert len(outputs) == 48
    assert len({(x["engine_id"], x["symbol"], x["horizon"]) for x in outputs}) == 48
    assert all(x["side"] == "WAIT" and x["evaluated"] is False for x in outputs)


def test_strategy_engine_registry_has_eight_distinct_implementations():
    assert len(ENGINES) == 8
    assert len({entry[2] for entry in ENGINES}) == 8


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
