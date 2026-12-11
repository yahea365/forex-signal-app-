from __future__ import annotations

import hashlib
import json

from app.quant_lab.release_137.artifacts import ArtifactRegistry
from app.quant_lab.release_137.config import ReleaseConfig
from app.quant_lab.release_137.gates import evaluate_candidate
from app.quant_lab.release_137.trace import DecisionTrace
from app.quant_lab.release_137.calibration import calibrate_chronologically
from app.quant_lab.release_137.artifact_sync import validate_bundle, _extract_safe
import zipfile


def _config(path):
    return ReleaseConfig(artifact_dir=str(path), log_dir=str(path), min_candles=20)


def test_missing_artifact_directory_is_explicit_and_nonfatal(tmp_path):
    report = ArtifactRegistry(_config(tmp_path / "missing")).inspect()
    assert report["state"] == "ARTIFACTS_UNAVAILABLE"
    assert report["reason"] == "MODEL_DIRECTORY_MISSING"
    assert report["ready"] is False


def test_artifact_registry_requires_eligible_file_and_matching_checksum(tmp_path):
    (tmp_path / "model.json").write_text('{"model":"test"}', encoding="utf-8")
    (tmp_path / "training_report.json").write_text(json.dumps({
        "model_version": "test-v1",
        "training_policy_version": "horizon-purged-wf-v2",
        "results": [{
            "symbol": "EURUSD", "cycle": "SCALP",
            "status": "RESEARCH_MODEL_PASSED_DIRECTIONAL_VALIDATION",
            "xgboost": {"artifact": "model.json", "inference_eligible": True}
        }]
    }), encoding="utf-8")
    digest = hashlib.sha256((tmp_path / "model.json").read_bytes()).hexdigest()
    report_digest = hashlib.sha256((tmp_path / "training_report.json").read_bytes()).hexdigest()
    (tmp_path / "artifact_manifest.json").write_text(json.dumps({"model_version":"test-v1","files":{
        "model.json":digest,"training_report.json":report_digest}}), encoding="utf-8")
    report = ArtifactRegistry(ReleaseConfig(artifact_dir=str(tmp_path), log_dir=str(tmp_path), min_candles=20, symbols=("EURUSD",), cycles=("SCALP",), models=("xgboost",))).inspect()
    assert report["ready"] is True
    assert report["ready_model_count"] == 1
    assert report["models"]["EURUSD"]["SCALP"]["models"]["xgboost"]["state"] == "VALIDATED_ARTIFACT_PRESENT"


def test_research_model_absence_does_not_veto_baseline_candidate():
    result = evaluate_candidate(
        {"direction":"BUY","entry":1.0850,"stop_loss":1.0830},
        symbol="EURUSD", cycle="SCALP", candle_count=250,
        min_candles=200, artifact_state="ARTIFACTS_UNAVAILABLE"
    )
    assert result["decision"] == "CANDIDATE_RETAINED"
    assert result["research_model_note"] == "RESEARCH_MODELS_NOT_READY"
    assert result["research_models_can_veto"] is False
    assert result["execution_enabled"] is False


def test_trace_records_and_reads_reason_codes(tmp_path):
    trace = DecisionTrace(str(tmp_path / "trace.jsonl"))
    trace.record({"kind":"ENGINE_NON_SIGNAL","symbol":"USDJPY","decision":"WAIT","reason_codes":["INSUFFICIENT_CANDLES"]})
    rows = trace.tail(10)
    assert len(rows) == 1
    assert rows[0]["reason_codes"] == ["INSUFFICIENT_CANDLES"]
    assert rows[0]["execution_enabled"] is False


def test_calibration_refuses_insufficient_or_leaky_random_split_data():
    result = calibrate_chronologically([], horizon_bars=24)
    assert result["state"] == "INSUFFICIENT_DATA"
    assert result["approved"] is False



def test_mobile_ui_displays_release_137_not_136():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "app/quant_lab/mobile/index.html").read_text(encoding="utf-8")
    assert "نسخه 1.3.7" in html
    assert "1.3.6" not in html



def test_release_bundle_requires_matching_report_manifest_and_hashes(tmp_path):
    model = tmp_path / "model.pt"
    model.write_bytes(b"research-model")
    digest = hashlib.sha256(model.read_bytes()).hexdigest()
    (tmp_path / "training_report.json").write_text(json.dumps({
        "model_version": "release-v1", "results": []
    }), encoding="utf-8")
    (tmp_path / "artifact_manifest.json").write_text(json.dumps({
        "model_version": "release-v1", "files": {"model.pt": digest}
    }), encoding="utf-8")
    assert validate_bundle(tmp_path)["ok"] is True
    model.write_bytes(b"tampered-model")
    assert validate_bundle(tmp_path)["reason"] == "ARTIFACT_CHECKSUM_MISMATCH"


def test_release_bundle_rejects_zip_path_traversal(tmp_path):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("../outside.txt", "unsafe")
    try:
        _extract_safe(archive, tmp_path / "out")
    except ValueError as exc:
        assert "unsafe" in str(exc)
    else:
        raise AssertionError("path traversal archive member was accepted")



def test_api_exposes_artifact_readiness_and_decision_trace_routes():
    from app.quant_lab.api import app
    paths = {route.path for route in app.routes}
    assert "/health/artifacts" in paths
    assert "/health/config" in paths
    assert "/api/quant/decision-trace/latest" in paths
    assert "/health" in paths


def test_artifact_registry_rejects_training_report_tampering(tmp_path):
    model_path = tmp_path / "model.json"
    model_path.write_text('{"model":"test"}', encoding="utf-8")
    report_path = tmp_path / "training_report.json"
    report_path.write_text(json.dumps({
        "model_version": "test-v2",
        "training_policy_version": "horizon-purged-wf-v2",
        "results": [{"symbol":"EURUSD","cycle":"SCALP",
                     "xgboost":{"artifact":"model.json","inference_eligible":True}}]
    }), encoding="utf-8")
    manifest = {
        "model_version": "test-v2",
        "files": {
            "model.json": hashlib.sha256(model_path.read_bytes()).hexdigest(),
            "training_report.json": hashlib.sha256(report_path.read_bytes()).hexdigest()
        }
    }
    (tmp_path / "artifact_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    report_path.write_text(report_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    report = ArtifactRegistry(ReleaseConfig(
        artifact_dir=str(tmp_path), log_dir=str(tmp_path), min_candles=20,
        symbols=("EURUSD",), cycles=("SCALP",), models=("xgboost",)
    )).inspect()
    assert report["manifest_state"] == "INVALID"
    assert report["ready"] is False


def test_artifact_registry_quarantines_legacy_training_policy(tmp_path):
    (tmp_path / "training_report.json").write_text(json.dumps({
        "model_version": "legacy-v1", "results": []
    }), encoding="utf-8")
    report = ArtifactRegistry(_config(tmp_path)).inspect()
    assert report["state"] == "ARTIFACTS_OUTDATED"
    assert report["reason"] == "TRAINING_POLICY_OUTDATED"
