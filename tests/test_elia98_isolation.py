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
    assert status["registered_engine_count"] == 8
    assert status["state"] == "WAIT_DATA"
    assert status["engine_mode"] == "RESEARCH_SHADOW_ONLY"
    assert status["shadow_mode"] is True
    assert len({engine["engine_id"] for engine in status["engines"]}) == 8
    assert all(engine["enabled"] for engine in status["engines"])
    assert all(engine["mode"] == "RESEARCH_SHADOW" for engine in status["engines"])
    assert all(engine["implementation_status"] == "PROTOTYPE_SHADOW_ACTIVE" for engine in status["engines"])
    assert all(item["evaluated"] is False for item in status["outputs"])
    assert all(item["execution_enabled"] is False for item in status["outputs"])
    assert all(item["method_mapping_status"] == "NOT_CLAIMED" for item in status["outputs"])
    assert status["can_modify_elia_quant_signals"] is False


def test_invalid_snapshot_fails_closed_for_all_48_engine_horizon_outputs():
    outputs = run_all_engines({"data_valid": False})
    assert len(outputs) == 48
    assert len({(x["engine_id"], x["symbol"], x["horizon"]) for x in outputs}) == 48
    assert all(x["side"] == "WAIT" and x["evaluated"] is False for x in outputs)


def test_strategy_engine_registry_has_eight_distinct_implementations():
    assert len(ENGINES) == 8
    assert len({entry[2] for entry in ENGINES}) == 8
    # Prototype code remains disconnected from the production status/decision API.


def test_research_manifest_preserves_audit_status_without_false_approval():
    manifest = get_research_manifest()
    assert manifest["research_scope"]["disciplinary_architecture"] == "5x12"
    assert manifest["research_scope"]["method_registry"] == "METHOD-001..METHOD-070"
    assert manifest["research_scope"]["method_matrix"] == "12x12"
    assert manifest["engine_policy"]["registered_output_slots_per_full_run"] == 48
    assert manifest["engine_policy"]["evaluation_status"] == "RESEARCH_SHADOW_PROTOTYPES_ACTIVE_NOT_SCIENTIFICALLY_APPROVED"
    assert manifest["engine_policy"]["all_engines_must_be_evaluated_when_inputs_are_valid"] is True
    assert manifest["engine_policy"]["activation_mode"] == "RESEARCH_SHADOW_ONLY"
    assert manifest["method_identity_ledger"]["METHOD-008..012"]["status"] == "UNRESOLVED"
    assert manifest["method_identity_ledger"]["METHOD-059"]["name"] == "Optimal Transport"
    assert manifest["additional_research_blocks"][-1]["status"] == "UNVERIFIED_NOT_AUDITED"
    assert manifest["audit_and_acceptance"]["test_inventory"]["experimentally_validated_tests_recorded"] == 0
    assert manifest["audit_and_acceptance"]["latest_documented_stage"] == "AUDIT-177"
    assert manifest["audit_and_acceptance"]["latest_stage_record"]["scientific_acceptance"] == "NOT_ACCEPTED"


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
    assert client.get("/yk65").status_code == 200
    assert client.get("/elia98").status_code == 200


def test_valid_synthetic_fixture_runs_all_48_independent_engine_slots():
    # Deterministic test-only fixture; never used as market data in production.
    import math
    from datetime import datetime, timezone
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    bars = []
    price = 1.0800
    for i in range(200):
        close = price + i * 0.00002 + math.sin(i / 4) * 0.00003
        bars.append({
            "ts": now - (200-i) * 300_000,
            "open": close - 0.00001,
            "high": close + 0.00008,
            "low": close - 0.00008,
            "close": close,
            "complete": True,
            "source": "TEST_FIXTURE_ONLY",
        })
    snapshot = {
        "data_valid": True,
        "snapshot_id": "test-only-fixture",
        "quotes": {
            "EURUSD": {"bid": 1.08395, "ask": 1.08400, "spread_pips": 0.5},
            "GBPUSD": {"bid": 1.2700, "ask": 1.2701, "spread_pips": 1.0},
        },
        "bars": {
            symbol: {frame: bars for frame in ("M5", "M15", "H1", "H4", "D1")}
            for symbol in ("EURUSD", "GBPUSD")
        },
    }
    outputs = run_all_engines(snapshot)
    assert len(outputs) == 48
    assert all(x["evaluated"] is True for x in outputs)
    for item in outputs:
        assert item["engine_id"] in {x[0] for x in ENGINES}
        assert item["snapshot_id"] == "test-only-fixture"
        assert item["execution_enabled"] is False
        if item["side"] in {"BUY", "SELL"}:
            assert item["confidence_type"] == "HEURISTIC_UNCALIBRATED_SCORE_NOT_PROBABILITY"
            assert isinstance(item["valid_until_ms"], int)
            assert item["valid_until_ms"] > 0
        if item["side"] == "BUY":
            assert item["stop_loss"] < item["entry"] < item["take_profits"][0] < item["take_profits"][1] < item["take_profits"][2]
        elif item["side"] == "SELL":
            assert item["take_profits"][2] < item["take_profits"][1] < item["take_profits"][0] < item["entry"] < item["stop_loss"]


def test_research_architecture_enumerates_60_144_and_70_without_inventing_labels():
    from app.quant_lab.elia98.research_architecture import get_research_architecture
    architecture = get_research_architecture()
    assert architecture["disciplinary_architecture"]["discipline_count"] == 5
    assert len(architecture["disciplinary_architecture"]["disciplines"]) == 5
    assert architecture["disciplinary_architecture"]["cell_count"] == 60
    assert len(architecture["disciplinary_architecture"]["cells"]) == 60
    assert architecture["interaction_matrix"]["cell_count"] == 144
    assert len(architecture["interaction_matrix"]["cells"]) == 144
    assert architecture["method_count"] == 70
    assert [x["method_id"] for x in architecture["methods"]] == [
        f"METHOD-{i:03d}" for i in range(1, 71)
    ]
    assert architecture["methods"][7]["status"] == "UNRESOLVED"
    assert architecture["methods"][58]["historical_name"] is None
    assert architecture["methods"][58]["research_label"] == "Optimal Transport"
    assert [x["historical_name"] for x in architecture["methods"][0:7]] == [
        "Log Returns", "Velocity", "Acceleration", "Jerk",
        "Integral of Motion", "Area Deviation", "Curvature",
    ]
    assert all(x["historical_name"] is None for x in architecture["methods"][7:58])


def test_macro_context_is_advisory_and_does_not_veto_engine_side():
    from app.quant_lab.elia98.macro_context import macro_context_for
    import time
    now = int(time.time() * 1000)
    context = macro_context_for(
        "EURUSD", "BUY",
        {
            "dxy": {"status": "valid", "trend": "BUY", "value": 104.5},
            "news": {"status": "available", "coverage_complete": True, "events": [
                {"id": "test", "name": "US CPI", "currency": "USD",
                 "impact": "high", "event_at_ms": now + 5 * 60_000,
                 "time_mode": "exact"}
            ]},
        },
        now_ms=now,
    )
    assert context["dxy"]["pair_alignment"] == "CONFLICTING"
    assert context["news"]["high_impact_within_15m"] == 1
    assert context["decision_effect"] == "ANNOTATION_ONLY_NO_HARD_VETO"
    assert context["execution_enabled"] is False


def test_engine_outputs_include_macro_context_for_each_valid_snapshot_slot():
    import math
    from datetime import datetime, timezone
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    bars = []
    for i in range(200):
        close = 1.08 + i * 0.00002 + math.sin(i / 4) * 0.00003
        bars.append({"ts": now - (200-i) * 300_000, "open": close - 0.00001,
                     "high": close + 0.00008, "low": close - 0.00008,
                     "close": close, "complete": True})
    snapshot = {
        "data_valid": True, "snapshot_id": "macro-test",
        "quotes": {"EURUSD": {"bid": 1.08395, "ask": 1.08400, "spread_pips": 0.5},
                   "GBPUSD": {"bid": 1.2700, "ask": 1.2701, "spread_pips": 1.0}},
        "bars": {symbol: {frame: bars for frame in ("M5", "M15", "H1", "H4", "D1")}
                 for symbol in ("EURUSD", "GBPUSD")},
        "dxy": {"status": "valid", "trend": "SELL", "value": 104.5},
        "news": {"status": "available", "coverage_complete": True, "events": []},
    }
    outputs = run_all_engines(snapshot)
    assert len(outputs) == 48
    assert all("macro_context" in item for item in outputs)
    assert all(item["macro_context"]["decision_effect"] == "ANNOTATION_ONLY_NO_HARD_VETO"
               for item in outputs)
    assert all(item["execution_enabled"] is False for item in outputs)


def test_elia98_is_a_separate_removable_tab_inside_elia_quant():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    shell = (root / "app/quant_lab/mobile/index.html").read_text(encoding="utf-8")
    api = (root / "app/quant_lab/api.py").read_text(encoding="utf-8")
    remover = (root / "scripts/remove_elia98.py").read_text(encoding="utf-8")

    assert 'data-tab="yk65"' in shell
    assert 'data-home-tab="yk65"' in shell
    assert "YK65" in shell
    assert "۱۶ بخش تخصصی" in shell
    assert 'data-panel="yk65"' in shell
    assert 'src="/yk65"' in shell
    assert "<!-- BEGIN OPTIONAL ELIA98 NAV -->" in shell
    assert "<!-- BEGIN OPTIONAL ELIA98 PANEL -->" in shell
    assert "# BEGIN OPTIONAL ELIA98 MODULE" in api
    assert "shutil.rmtree(path)" in remover
    assert 'glob("test_elia98_*.py")' in remover
    assert "app/quant_lab/elia98" in remover
    assert "ELIA QUANT engines, market cache, signals, history, settings" in remover


def test_valid_market_snapshot_runs_shadow_engines_but_keeps_decisions_unapproved(monkeypatch):
    import importlib
    router_module = importlib.import_module("app.quant_lab.elia98.router")
    from app.quant_lab.elia98.engine_contracts import ENGINE_IDS
    snapshot = {
        "data_valid": True,
        "snapshot_id": "verified-shape-test-snapshot",
        "quotes": {},
        "bars": {},
        "dxy": {},
        "news": {},
    }
    market = {
        "state": "READY",
        "provider": "ELIA_QUANT_SHARED_READ_ONLY",
        "quotes": {},
        "candles": {},
        "read_only": True,
        "execution_enabled": False,
    }
    monkeypatch.setattr(router_module, "_shared_quant_snapshot", lambda: (snapshot, market))
    status = router_module.build_status()
    assert status["state"] == "SHADOW_RUNNING"
    assert status["registered_engine_count"] == len(ENGINE_IDS) == 8
    assert status["active_engine_count"] == 8
    assert len(status["outputs"]) == 48
    assert all(item["evaluated"] is True for item in status["outputs"])
    assert all(item["evaluated"] is True for item in status["outputs"])
    assert all(item["identity_status"] == "NEW_OPERATIONAL_STRATEGY_NOT_HISTORICAL_METHOD" for item in status["outputs"])
    assert all(item["execution_enabled"] is False for item in status["outputs"])
    assert all(item["macro_context"]["decision_effect"] == "ANNOTATION_ONLY_NO_HARD_VETO" for item in status["outputs"])



def test_removal_script_removes_only_optional_module_in_disposable_project(tmp_path):
    from pathlib import Path
    import shutil
    import subprocess
    import sys

    source_root = Path(__file__).resolve().parents[1]
    fixture_root = tmp_path
    for relative in (
        "app/quant_lab/api.py",
        "app/quant_lab/mobile/index.html",
        "Makefile",
        "scripts/remove_elia98.py",
    ):
        target = fixture_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_root / relative, target)

    (fixture_root / "app/quant_lab/elia98").mkdir(parents=True)
    (fixture_root / "app/quant_lab/elia98/router.py").write_text("optional", encoding="utf-8")
    (fixture_root / "app/quant_lab/mobile/elia98.html").write_text("legacy optional", encoding="utf-8")
    (fixture_root / "app/quant_lab/mobile/yk65.html").write_text("optional", encoding="utf-8")
    (fixture_root / "app/quant_lab/mobile/static").mkdir(parents=True, exist_ok=True)
    (fixture_root / "app/quant_lab/mobile/static/elia98.css").write_text("optional", encoding="utf-8")
    (fixture_root / "app/quant_lab/mobile/static/elia98.js").write_text("optional", encoding="utf-8")
    workflow = fixture_root / ".github/workflows/elia98-module-ci.yml"
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow.write_text("optional", encoding="utf-8")
    tests_dir = fixture_root / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_elia98_fixture.py").write_text("optional", encoding="utf-8")
    (tests_dir / "test_core_fixture.py").write_text("core", encoding="utf-8")
    core_sentinel = fixture_root / "app/quant_lab/core_fixture.py"
    core_sentinel.write_text("core", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(fixture_root / "scripts/remove_elia98.py"), "--confirm"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (fixture_root / "app/quant_lab/elia98").exists()
    assert not (fixture_root / "app/quant_lab/mobile/elia98.html").exists()
    assert not (fixture_root / "app/quant_lab/mobile/yk65.html").exists()
    assert not (fixture_root / "app/quant_lab/mobile/static/elia98.css").exists()
    assert not (fixture_root / "app/quant_lab/mobile/static/elia98.js").exists()
    assert not workflow.exists()
    assert not (tests_dir / "test_elia98_fixture.py").exists()
    assert (tests_dir / "test_core_fixture.py").read_text(encoding="utf-8") == "core"
    assert core_sentinel.read_text(encoding="utf-8") == "core"
    assert "BEGIN OPTIONAL ELIA98" not in (fixture_root / "app/quant_lab/api.py").read_text(encoding="utf-8")
    assert "BEGIN OPTIONAL ELIA98" not in (fixture_root / "app/quant_lab/mobile/index.html").read_text(encoding="utf-8")
    assert "BEGIN OPTIONAL ELIA98" not in (fixture_root / "Makefile").read_text(encoding="utf-8")


def test_status_reads_shared_cache_without_requiring_page_bootstrap(monkeypatch):
    import app.quant_lab.elia98.router as module

    snapshot = {
        "provider": "ELIA_QUANT_SHARED_READ_ONLY",
        "snapshot_id": "shared-cache-test",
        "received_at_ms": 1_800_000_000_000,
        "quotes": {},
        "bars": {},
        "data_valid": True,
        "read_only": True,
        "execution_enabled": False,
    }
    market = {
        "state": "READY",
        "provider": "ELIA_QUANT_SHARED_READ_ONLY",
        "quotes": {},
        "candles": {},
        "read_only": True,
        "execution_enabled": False,
    }
    monkeypatch.setattr(module, "_shared_quant_snapshot", lambda: (snapshot, market))
    status = module.build_status()
    assert status["state"] == "SHADOW_RUNNING"
    assert status["data_valid"] is True
    assert status["engine_evaluations"] == 48
    assert status["active_engine_count"] == 8
    assert len(status["outputs"]) == 48
    assert all(item["evaluated"] is True for item in status["outputs"])


def test_mobile_ui_never_labels_unapproved_engines_as_implemented():
    from pathlib import Path
    script = (Path(__file__).resolve().parents[1] /
              "app/quant_lab/mobile/static/elia98.js").read_text(encoding="utf-8")
    assert "engine.implementation_status||'NOT_IMPLEMENTED'" in script
    assert "engine.implementation_status||'IMPLEMENTED'" not in script


def test_status_runs_all_eight_prototypes_in_shadow_mode_without_activating_decisions():
    from app.quant_lab.elia98.router import _shared_quant_snapshot
    import math, time
    from datetime import datetime, timezone
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    bars = []
    for i in range(200):
        close = 1.0800 + i * 0.00002 + math.sin(i / 4) * 0.00003
        bars.append({"ts": now - (200-i) * 300_000, "open": close - 0.00001,
                     "high": close + 0.00008, "low": close - 0.00008,
                     "close": close, "complete": True})
    snapshot = {
        "data_valid": True, "snapshot_id": "shadow-test",
        "quotes": {"EURUSD": {"bid": 1.08395, "ask": 1.08400, "spread_pips": 0.5},
                   "GBPUSD": {"bid": 1.2700, "ask": 1.2701, "spread_pips": 1.0}},
        "bars": {symbol: {frame: bars for frame in ("M5", "M15", "H1", "H4", "D1")}
                 for symbol in ("EURUSD", "GBPUSD")},
    }
    from app.quant_lab.elia98.strategies import run_all_engines
    outputs = run_all_engines(snapshot)
    assert len(outputs) == 48
    assert len({x["engine_id"] for x in outputs}) == 8
    assert all(x["evaluated"] for x in outputs)
    assert all(x["execution_enabled"] is False for x in outputs)
    assert all(x["implementation_status"] == "PROTOTYPE_SHADOW_ACTIVE" for x in outputs)
    from app.quant_lab.elia98.engine_contracts import build_decisions
    decisions = build_decisions(engine_outputs=outputs, data_valid=True)
    assert all(x["side"] == "WAIT" and x["eligible"] is False for x in decisions)
