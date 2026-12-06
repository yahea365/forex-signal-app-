"""Stages 801-1100: evidence validators and final fail-closed acceptance gates.

These are offline validators. They do not fetch feeds, run a live broker session,
install an app, send push messages, deploy, or place orders.
"""
from __future__ import annotations
from pathlib import Path
from typing import Any
import hashlib, json, math


def verify_artifact_manifest(manifest: Any, *, base_dir: Path) -> dict[str, Any]:
    if not isinstance(manifest, dict) or not isinstance(manifest.get("artifacts"), list):
        return {"status": "WAIT", "errors": ["manifest_invalid"], "verified": 0}
    errors, verified = [], 0
    for i, item in enumerate(manifest["artifacts"]):
        if not isinstance(item, dict):
            errors.append(f"artifact_{i}_invalid"); continue
        rel, expected = item.get("path"), item.get("sha256")
        if not isinstance(rel, str) or not isinstance(expected, str) or len(expected) != 64:
            errors.append(f"artifact_{i}_metadata_invalid"); continue
        path = (base_dir / rel).resolve()
        try:
            path.relative_to(base_dir.resolve())
        except ValueError:
            errors.append(f"artifact_{i}_path_escape"); continue
        if not path.is_file():
            errors.append(f"artifact_{i}_missing"); continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected.lower():
            errors.append(f"artifact_{i}_hash_mismatch")
        else:
            verified += 1
    return {"status": "PASS" if not errors and verified else "WAIT", "errors": errors, "verified": verified}


def audit_bid_ask_rows(rows: Any) -> dict[str, Any]:
    if not isinstance(rows, list) or not rows:
        return {"status": "WAIT", "valid_rows": 0, "errors": ["rows_missing"]}
    errors, previous = [], None
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f"row_{i}_invalid"); continue
        try:
            ts = row["ts"]
            raw_bid, raw_ask = row["bid"], row["ask"]
            if isinstance(raw_bid, bool) or isinstance(raw_ask, bool):
                raise ValueError
            bid, ask = float(raw_bid), float(raw_ask)
            if isinstance(ts, bool) or not isinstance(ts, int) or not math.isfinite(bid) or not math.isfinite(ask):
                raise ValueError
            if bid <= 0 or ask < bid: errors.append(f"row_{i}_invalid_market")
            if previous is not None and ts <= previous: errors.append(f"row_{i}_timestamp_order")
            previous = ts
        except (KeyError, TypeError, ValueError, OverflowError):
            errors.append(f"row_{i}_invalid_fields")
    return {"status": "PASS" if not errors else "WAIT", "valid_rows": len(rows) if not errors else 0, "errors": errors}


def final_release_gate(evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    """All external gates require explicit verified evidence; no inferred PASS."""
    evidence = evidence if isinstance(evidence, dict) else {}
    required = ("security_audit_ref", "independent_feed_ref", "walkforward_report_ref",
                "staging_restart_ref", "android_acceptance_ref", "push_acceptance_ref")
    refs = {key: bool(isinstance(evidence.get(key), str) and evidence[key].strip()) for key in required}
    attested = evidence.get("reviewed_by_operator") is True
    ready = all(refs.values()) and attested
    return {"status": "READY_FOR_OWNER_REVIEW" if ready else "NOT_RELEASE_READY",
            "evidence_references": refs, "operator_reviewed": attested,
            "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0,
            "next_action": "owner_must_make_separate_release_decision" if ready else "collect_and_review_missing_evidence"}
