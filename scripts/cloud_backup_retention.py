#!/usr/bin/env python3
"""Create a verified SQLite backup and prune only old, verified project backups."""
from __future__ import annotations
import argparse, json, os, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cloud_db_backup import backup, verify
from cloud_backup_manifest import create as create_manifest, verify as verify_manifest

PREFIX = "fx-app-"
SUFFIX = ".sqlite3"

def run(directory: Path, keep: int = 14) -> dict:
    if keep < 2:
        raise ValueError("retention must keep at least two backups")
    directory.mkdir(parents=True, exist_ok=True)
    directory = directory.resolve()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    final = directory / f"{PREFIX}{stamp}{SUFFIX}"
    if final.exists():
        raise FileExistsError("backup name already exists")
    temp = directory / (final.name + ".partial")
    if temp.exists() or temp.is_symlink():
        raise FileExistsError("temporary backup path already exists")
    try:
        created = backup(temp)
        checked = verify(temp)
        if not checked.get("ok"):
            raise RuntimeError("new backup failed integrity verification")
        os.chmod(temp, 0o600)
        os.replace(temp, final)
        manifest_result = create_manifest(final)
        if not manifest_result.get("ok"):
            raise RuntimeError("backup manifest creation failed")
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    candidates = sorted(
        (p for p in directory.iterdir() if p.is_file() and not p.is_symlink()
         and p.name.startswith(PREFIX) and p.name.endswith(SUFFIX)),
        key=lambda p: p.stat().st_mtime_ns, reverse=True,
    )
    removed = []
    for old in candidates[keep:]:
        # Never delete a file unless it is a valid SQLite backup and is not the new backup.
        if old == final or not verify(old).get("ok") or not verify_manifest(old).get("ok"):
            continue
        old.unlink()
        old.with_name(old.name + ".manifest.json").unlink(missing_ok=True)
        removed.append(old.name)
    return {"ok": True, "backup": final.name, "bytes": created["bytes"],
            "integrity": "ok", "manifest": final.name + ".manifest.json", "retained": min(len(candidates), keep),
            "pruned": removed, "secrets_values_exposed": False,
            "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--keep", type=int, default=14)
    args = parser.parse_args()
    try:
        result = run(args.directory, args.keep)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": type(exc).__name__, "secrets_values_exposed": False}, ensure_ascii=False))
        raise SystemExit(2)
