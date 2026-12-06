#!/usr/bin/env python3
"""Create a redacted, hash-addressed evidence bundle for offsite backup/restore."""
from __future__ import annotations
import argparse, hashlib, json, os
from datetime import datetime, timezone
from pathlib import Path


def _load(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("evidence_file_missing_or_unsafe")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("evidence_must_be_object")
    return value


def build(backup_path: Path, restore_path: Path, output: Path) -> dict:
    backup = _load(backup_path)
    restore = _load(restore_path)
    if backup.get("status") != "OFFSITE_BACKUP_VERIFIED" or backup.get("remote_bytes_verified") is not True or backup.get("manifest_verified") is not True:
        raise ValueError("offsite_backup_evidence_not_verified")
    if restore.get("status") != "OFFSITE_RESTORE_VERIFIED" or restore.get("manifest_verified") is not True or restore.get("production_database_modified") is not False:
        raise ValueError("offsite_restore_evidence_not_verified")
    if backup.get("backup") != restore.get("backup") or not backup.get("sha256"):
        raise ValueError("backup_restore_evidence_mismatch")
    bundle = {
        "format": "fx-offsite-dr-evidence-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "backup": {"status": backup["status"], "backup": backup["backup"],
                   "sha256": backup["sha256"], "bytes": backup.get("bytes"),
                   "remote_bytes_verified": True, "manifest_verified": True},
        "restore": {"status": restore["status"], "backup": restore["backup"],
                    "sqlite_integrity": restore.get("sqlite_integrity"),
                    "manifest_verified": True, "production_database_modified": False},
        "remote_target_redacted": True,
        "secrets_values_exposed": False,
        "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0,
    }
    raw = json.dumps(bundle, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    bundle["evidence_sha256"] = hashlib.sha256(raw).hexdigest()
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError("evidence_output_exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_name(output.name + ".partial")
    try:
        with temp.open("x", encoding="utf-8") as stream:
            json.dump(bundle, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp, 0o600)
        os.replace(temp, output)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    return {"status": "OFFSITE_DR_EVIDENCE_READY", "evidence": output.name,
            "evidence_sha256": bundle["evidence_sha256"], "secrets_values_exposed": False,
            "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("backup_evidence", type=Path)
    parser.add_argument("restore_evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        result = build(args.backup_evidence, args.restore_evidence, args.output)
    except Exception as exc:
        result = {"status": "BLOCKED", "reason": type(exc).__name__, "secrets_values_exposed": False,
                  "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") == "OFFSITE_DR_EVIDENCE_READY" else 2

if __name__ == "__main__":
    raise SystemExit(main())
