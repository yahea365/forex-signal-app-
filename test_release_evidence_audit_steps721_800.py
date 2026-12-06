from pathlib import Path
from release_evidence_audit_steps721_800 import audit_pwa_assets, external_acceptance_gate

def test_pwa_audit_reports_assets_but_not_device_or_push():
    root = Path(__file__).resolve().parent
    result = audit_pwa_assets(root)
    assert result["status"] == "PASS"
    assert result["device_install_verified"] is False
    assert result["push_verified"] is False
    assert result["deployment_allowed"] is False

def test_external_gate_requires_all_references_and_attestation():
    assert external_acceptance_gate({})["status"] == "EXTERNAL_BLOCKED"
    evidence = {k: "evidence-ref" for k in ("staging_url", "tls_probe_id", "provider_capture_id", "android_test_id", "push_test_id")}
    evidence.update(operator_attested=True, evidence_reviewed=True)
    result = external_acceptance_gate(evidence)
    assert result["status"] == "PASS"
    assert result["deployment_allowed"] is False
