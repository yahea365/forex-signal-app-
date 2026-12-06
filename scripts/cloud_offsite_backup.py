#!/usr/bin/env python3
"""Credential-safe rclone adapter for verified off-host backup publication/restore.

The rclone config and provider credentials must live outside this repository.
This module is intentionally adapter-driven so tests never access a real cloud.
"""
from __future__ import annotations
import json, re, subprocess
from pathlib import Path
from typing import Callable

REMOTE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9._/-]+$")
BACKUP_RE = re.compile(r"^fx-app-[0-9]{8}T[0-9]{6}Z\.sqlite3$")

class OffsiteError(RuntimeError):
    pass

def validate_remote(remote: str) -> str:
    if not isinstance(remote, str) or "://" in remote or not REMOTE_RE.fullmatch(remote) or ".." in remote.split(":", 1)[1].split("/"):
        raise ValueError("remote_target_invalid")
    return remote.rstrip("/")

def _run(args: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(["rclone", *args], capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OffsiteError(type(exc).__name__) from None
    if result.returncode != 0:
        # Never surface stdout/stderr: remote errors can contain private config details.
        raise OffsiteError("rclone_operation_failed")
    return result

def publish(backup: Path, remote_root: str, runner: Callable = _run) -> dict:
    backup = Path(backup)
    if backup.is_symlink() or not backup.is_file() or not BACKUP_RE.fullmatch(backup.name):
        raise ValueError("backup_file_invalid")
    manifest_path = backup.with_name(backup.name + ".manifest.json")
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("backup_manifest_missing")
    # Import locally to keep script directly executable from the repository.
    from cloud_backup_manifest import verify as verify_manifest
    from cloud_db_backup import verify as verify_sqlite
    if not verify_manifest(backup).get("ok") or not verify_sqlite(backup).get("ok"):
        raise ValueError("local_backup_verification_failed")
    remote_root = validate_remote(remote_root)
    remote_backup = f"{remote_root}/{backup.name}"
    remote_manifest = remote_backup + ".manifest.json"
    runner(["copyto", str(backup), remote_backup])
    runner(["copyto", str(manifest_path), remote_manifest])
    # Download comparison verifies bytes at the remote destination, not just upload exit status.
    runner(["check", "--download", str(backup), remote_root, "--include", backup.name])
    manifest_result = runner(["cat", remote_manifest])
    try:
        remote_meta = json.loads(manifest_result.stdout)
        local_meta = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (ValueError, OSError, json.JSONDecodeError):
        raise OffsiteError("remote_manifest_invalid") from None
    if remote_meta != local_meta:
        raise OffsiteError("remote_manifest_mismatch")
    return {"status": "OFFSITE_BACKUP_VERIFIED", "backup": backup.name,
            "sha256": local_meta["sha256"], "bytes": local_meta["size_bytes"],
            "remote_target_redacted": True, "remote_bytes_verified": True,
            "manifest_verified": True, "secrets_values_exposed": False,
            "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0}

def restore(remote_root: str, backup_name: str, destination_dir: Path, runner: Callable = _run) -> dict:
    remote_root = validate_remote(remote_root)
    if not isinstance(backup_name, str) or not BACKUP_RE.fullmatch(backup_name):
        raise ValueError("backup_name_invalid")
    destination_dir = Path(destination_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination_dir = destination_dir.resolve()
    backup = destination_dir / backup_name
    manifest = backup.with_name(backup.name + ".manifest.json")
    if backup.exists() or manifest.exists() or backup.is_symlink() or manifest.is_symlink():
        raise FileExistsError("restore_destination_exists")
    try:
        runner(["copyto", f"{remote_root}/{backup_name}", str(backup)])
        runner(["copyto", f"{remote_root}/{backup_name}.manifest.json", str(manifest)])
        from cloud_backup_manifest import verify as verify_manifest
        from cloud_db_backup import verify as verify_sqlite
        if not verify_manifest(backup).get("ok"):
            raise OffsiteError("restored_manifest_verification_failed")
        integrity = verify_sqlite(backup)
        if not integrity.get("ok"):
            raise OffsiteError("restored_sqlite_integrity_failed")
        return {"status": "OFFSITE_RESTORE_VERIFIED", "backup": backup_name,
                "restore_path": str(backup), "sqlite_integrity": integrity.get("integrity"),
                "manifest_verified": True, "production_database_modified": False,
                "secrets_values_exposed": False, "deployment_allowed": False,
                "execution_enabled": False, "orders_sent": 0}
    except Exception:
        backup.unlink(missing_ok=True)
        manifest.unlink(missing_ok=True)
        raise
