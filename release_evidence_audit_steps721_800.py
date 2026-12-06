"""Stages 721-800: local API/PWA static evidence audit. No external claims."""
from __future__ import annotations
from pathlib import Path
import hashlib
from typing import Any

REQUIRED_PWA = ("index.html", "manifest.webmanifest", "sw.js", "icon-192.png", "icon-512.png")

def audit_pwa_assets(root: Path) -> dict[str, Any]:
    static = root / "app" / "static"
    assets = {}
    for name in REQUIRED_PWA:
        path = static / name
        valid = path.is_file() and path.stat().st_size > 0
        assets[name] = {"present": valid, "size_bytes": path.stat().st_size if valid else 0,
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest() if valid else None}
    ok = all(v["present"] for v in assets.values())
    return {"status": "PASS" if ok else "WAIT", "assets": assets,
            "device_install_verified": False, "push_verified": False,
            "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0}

def external_acceptance_gate(evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    """Never infer external acceptance from config flags or caller booleans alone."""
    evidence = evidence if isinstance(evidence, dict) else {}
    required = ("staging_url", "tls_probe_id", "provider_capture_id", "android_test_id", "push_test_id")
    supplied = {key: bool(isinstance(evidence.get(key), str) and evidence[key].strip()) for key in required}
    # IDs are references only; a human/operator must still attest and attach evidence externally.
    attested = evidence.get("operator_attested") is True and evidence.get("evidence_reviewed") is True
    passed = all(supplied.values()) and attested
    return {"status": "PASS" if passed else "EXTERNAL_BLOCKED", "references_present": supplied,
            "operator_attested": attested, "deployment_allowed": False,
            "execution_enabled": False, "orders_sent": 0}
