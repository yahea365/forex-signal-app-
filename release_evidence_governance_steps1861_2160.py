"""Offline release-evidence governance helpers, stages 1861-2160.

Deterministic local tooling only: no network, credentials, deployment, push,
APK build, or order execution. All acceptance decisions fail closed.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Mapping, Iterable

from provider_evidence_ledger_steps1761_1860 import ProviderEvidenceLedger


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _identifier(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._:-]{3,80}", value) is not None


class FixtureContractRegistry:
    """Explicit versioned fixture contracts; no assertion of live API compatibility."""
    def __init__(self) -> None:
        self._contracts: dict[tuple[str, str], dict[str, Any]] = {}

    def register(self, provider: str, version: str, *, required: Iterable[str],
                 optional: Iterable[str] = ()) -> None:
        if provider not in {"tiingo", "dxy", "news"} or not _identifier(version):
            raise ValueError("invalid_contract_identity")
        req, opt = set(required), set(optional)
        if not req or req & opt or any(not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", x) for x in req | opt):
            raise ValueError("invalid_contract_fields")
        key = (provider, version)
        value = {"required": sorted(req), "optional": sorted(opt)}
        prior = self._contracts.get(key)
        if prior is not None and prior != value:
            raise ValueError("contract_version_immutable")
        self._contracts[key] = value

    def validate(self, provider: str, version: str, payload: Any) -> dict[str, Any]:
        contract = self._contracts.get((provider, version))
        if contract is None:
            return {"status": "WAIT", "reason": "unknown_contract"}
        if not isinstance(payload, Mapping):
            return {"status": "WAIT", "reason": "payload_not_object"}
        keys = set(payload)
        missing = sorted(set(contract["required"]) - keys)
        unexpected = sorted(keys - set(contract["required"]) - set(contract["optional"]))
        if missing or unexpected:
            return {"status": "WAIT", "reason": "contract_mismatch",
                    "missing": missing, "unexpected": unexpected}
        # JSON encoding rejects NaN, infinity, non-serializable values and non-string keys.
        try:
            _canonical(dict(payload))
        except (TypeError, ValueError):
            return {"status": "WAIT", "reason": "payload_not_canonical_json"}
        return {"status": "PASS", "provider": provider, "contract_version": version}

    def compatibility(self, provider: str, old_version: str, new_version: str) -> dict[str, Any]:
        old = self._contracts.get((provider, old_version))
        new = self._contracts.get((provider, new_version))
        if old is None or new is None:
            return {"status": "WAIT", "reason": "unknown_contract"}
        old_fields = set(old["required"]) | set(old["optional"])
        new_fields = set(new["required"]) | set(new["optional"])
        removed = sorted(old_fields - new_fields)
        newly_required = sorted(set(new["required"]) - set(old["required"]))
        compatible = not removed and not newly_required
        return {"status": "PASS" if compatible else "WAIT",
                "backward_compatible": compatible, "removed_fields": removed,
                "newly_required_fields": newly_required}


def build_evidence_manifest(root: str | Path, relative_paths: Iterable[str]) -> dict[str, Any]:
    """Hash regular files under root; reject traversal, symlinks and secret-like paths."""
    base = Path(root).resolve()
    entries = []
    seen: set[str] = set()
    for raw in relative_paths:
        if not isinstance(raw, str) or not raw or "\\" in raw:
            raise ValueError("invalid_relative_path")
        rel = Path(raw)
        if rel.is_absolute() or ".." in rel.parts or raw in seen:
            raise ValueError("unsafe_or_duplicate_path")
        if re.search(r"(?i)(\.env|secret|credential|private.?key|token|password)", raw):
            raise ValueError("secret_like_path_forbidden")
        seen.add(raw)
        candidate = base / rel
        if candidate.is_symlink() or not candidate.is_file():
            raise ValueError("evidence_file_missing_or_symlink")
        resolved = candidate.resolve()
        if base not in resolved.parents:
            raise ValueError("path_escape")
        digest = hashlib.sha256()
        size = 0
        with resolved.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(chunk)
                digest.update(chunk)
        entries.append({"path": raw, "size_bytes": size, "sha256": digest.hexdigest()})
    entries.sort(key=lambda x: x["path"])
    body = {"manifest_version": "1", "entries": entries}
    body["manifest_sha256"] = hashlib.sha256(_canonical(body)).hexdigest()
    return body


def verify_evidence_manifest(root: str | Path, manifest: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(manifest, Mapping) or set(manifest) != {"manifest_version", "entries", "manifest_sha256"}:
        return {"status": "FAIL", "reason": "manifest_shape_invalid"}
    if manifest.get("manifest_version") != "1" or not isinstance(manifest.get("entries"), list):
        return {"status": "FAIL", "reason": "manifest_version_invalid"}
    body = {"manifest_version": manifest["manifest_version"], "entries": manifest["entries"]}
    try:
        expected = hashlib.sha256(_canonical(body)).hexdigest()
    except (TypeError, ValueError):
        return {"status": "FAIL", "reason": "manifest_content_invalid"}
    if not isinstance(manifest.get("manifest_sha256"), str) or not hmac.compare_digest(expected, manifest["manifest_sha256"]):
        return {"status": "FAIL", "reason": "manifest_hash_invalid"}
    try:
        if any(not isinstance(x, Mapping) or set(x) != {"path", "size_bytes", "sha256"} for x in manifest["entries"]):
            raise ValueError("invalid_entry")
        rebuilt = build_evidence_manifest(root, [x["path"] for x in manifest["entries"]])
    except (ValueError, KeyError, TypeError):
        return {"status": "FAIL", "reason": "evidence_rebuild_failed"}
    if rebuilt != dict(manifest):
        return {"status": "FAIL", "reason": "evidence_content_mismatch"}
    return {"status": "PASS", "files": len(rebuilt["entries"]), "manifest_sha256": expected}


def backup_verified_ledger(source: str | Path, destination: str | Path) -> dict[str, Any]:
    """SQLite online backup; destination must not exist; verify both copies."""
    src, dst = Path(source), Path(destination)
    if not src.is_file() or dst.exists() or src.resolve() == dst.resolve():
        return {"status": "WAIT", "reason": "backup_paths_invalid"}
    source_check = ProviderEvidenceLedger(src).verify()
    if source_check.get("status") != "PASS":
        return {"status": "WAIT", "reason": "source_ledger_invalid"}
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sqlite3.connect(str(src)) as source_db, sqlite3.connect(str(dst)) as target_db:
            source_db.backup(target_db)
        try:
            os.chmod(dst, 0o600)
        except OSError:
            pass
        target_check = ProviderEvidenceLedger(dst).verify()
        if target_check.get("status") != "PASS" or target_check.get("head_hash") != source_check.get("head_hash"):
            dst.unlink(missing_ok=True)
            return {"status": "FAIL", "reason": "backup_verification_failed"}
        return {"status": "PASS", "records": target_check["records"],
                "head_hash": target_check["head_hash"], "permissions_requested": "0600"}
    except (sqlite3.Error, OSError):
        dst.unlink(missing_ok=True)
        return {"status": "FAIL", "reason": "backup_io_failed"}


def fault_matrix_result(scenario: str, *, observed_behavior: str) -> dict[str, Any]:
    """Classify deterministic fault-test observations; unknown cases remain WAIT."""
    expected = {
        "provider_timeout": "WAIT_NO_SIGNAL",
        "stale_quote": "WAIT_NO_SIGNAL",
        "invalid_schema": "WAIT_NO_SIGNAL",
        "ledger_tamper": "FAIL_CLOSED",
        "missing_secret": "WAIT_NOT_AUTHENTICATED",
        "unknown_provider": "WAIT_NOT_CONFIGURED",
        "network_unavailable": "WAIT_NO_SIGNAL",
    }
    if scenario not in expected:
        return {"status": "WAIT", "reason": "unknown_fault_scenario"}
    passed = observed_behavior == expected[scenario]
    return {"status": "PASS" if passed else "FAIL", "scenario": scenario,
            "expected": expected[scenario], "observed": observed_behavior,
            "orders_sent": 0, "execution_enabled": False}


def release_evidence_gate(evidence: Mapping[str, Any] | None) -> dict[str, Any]:
    """Evidence completeness only; deliberately never authorizes deployment."""
    required = ("threat_model_id", "fault_test_id", "backup_restore_test_id",
                "fixture_contract_review_id", "manifest_audit_id", "operator_review_id")
    if not isinstance(evidence, Mapping):
        missing = list(required)
    else:
        missing = [k for k in required if not _identifier(evidence.get(k))]
    return {"status": "PASS" if not missing else "WAIT", "missing": missing,
            "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0}


def safety_invariants() -> dict[str, Any]:
    return {"execution_enabled": False, "deployment_allowed": False,
            "orders_sent": 0, "order_submission_capability": False}
