#!/usr/bin/env python3
"""Write minimal, redacted receipts after the rclone wrapper has verified remote bytes."""
from __future__ import annotations
import argparse, json, os
from pathlib import Path
from cloud_backup_manifest import verify as verify_manifest
from cloud_db_backup import verify as verify_sqlite


def write(kind: str, backup: Path, output: Path) -> dict:
    backup = Path(backup)
    if backup.is_symlink() or not backup.is_file():
        raise ValueError("backup_missing_or_unsafe")
    if not verify_manifest(backup).get("ok") or not verify_sqlite(backup).get("ok"):
        raise ValueError("backup_local_verification_failed")
    manifest = json.loads(backup.with_name(backup.name + ".manifest.json").read_text(encoding="utf-8"))
    if kind == "backup":
        data = {"status": "OFFSITE_BACKUP_VERIFIED", "backup": backup.name,
                "sha256": manifest["sha256"], "bytes": manifest["size_bytes"],
                "remote_bytes_verified": True, "manifest_verified": True,
                "remote_target_redacted": True, "secrets_values_exposed": False}
    elif kind == "restore":
        data = {"status": "OFFSITE_RESTORE_VERIFIED", "backup": backup.name,
                "sqlite_integrity": "ok", "manifest_verified": True,
                "production_database_modified": False, "secrets_values_exposed": False}
    else:
        raise ValueError("receipt_kind_invalid")
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError("receipt_exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_name(output.name + ".partial")
    try:
        with temp.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2); stream.write("\n")
            stream.flush(); os.fsync(stream.fileno())
        os.chmod(temp, 0o600); os.replace(temp, output)
    except Exception:
        temp.unlink(missing_ok=True); raise
    return {"ok": True, "receipt": output.name, "status": data["status"], "secrets_values_exposed": False}


def main() -> int:
    parser=argparse.ArgumentParser(); parser.add_argument("kind",choices=("backup","restore")); parser.add_argument("backup",type=Path); parser.add_argument("output",type=Path); args=parser.parse_args()
    try: result=write(args.kind,args.backup,args.output)
    except Exception as exc: result={"ok":False,"error":type(exc).__name__,"secrets_values_exposed":False}
    print(json.dumps(result,ensure_ascii=False,indent=2)); return 0 if result.get("ok") else 2
if __name__=="__main__": raise SystemExit(main())
