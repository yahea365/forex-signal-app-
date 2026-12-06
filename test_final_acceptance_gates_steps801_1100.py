import hashlib
from pathlib import Path
from final_acceptance_gates_steps801_1100 import verify_artifact_manifest, audit_bid_ask_rows, final_release_gate

def test_manifest_hash_and_path_escape(tmp_path):
    target = tmp_path / "sample.txt"
    target.write_text("evidence", encoding="utf-8")
    good = hashlib.sha256(target.read_bytes()).hexdigest()
    result = verify_artifact_manifest({"artifacts": [{"path": "sample.txt", "sha256": good}]}, base_dir=tmp_path)
    assert result["status"] == "PASS" and result["verified"] == 1
    escaped = verify_artifact_manifest({"artifacts": [{"path": "../outside", "sha256": "0" * 64}]}, base_dir=tmp_path)
    assert escaped["status"] == "WAIT"

def test_bid_ask_audit_fails_closed():
    assert audit_bid_ask_rows([])["status"] == "WAIT"
    assert audit_bid_ask_rows([{"ts": 2, "bid": 1.1, "ask": 1.2}, {"ts": 1, "bid": 1.1, "ask": 1.0}])["status"] == "WAIT"
    assert audit_bid_ask_rows([{"ts": 1, "bid": 1.1, "ask": 1.2}])["status"] == "PASS"

def test_final_gate_never_authorizes_deployment_or_execution():
    result = final_release_gate({})
    assert result["status"] == "NOT_RELEASE_READY"
    assert result["deployment_allowed"] is False
    assert result["execution_enabled"] is False and result["orders_sent"] == 0
