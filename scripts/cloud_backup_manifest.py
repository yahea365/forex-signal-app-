#!/usr/bin/env python3
"""Create and verify a SHA-256 sidecar manifest for a cloud SQLite backup."""
from __future__ import annotations
import argparse, hashlib, json, os
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create(path: Path) -> dict:
    path = Path(path).expanduser()
    if path.is_symlink() or not path.is_file():
        raise ValueError("backup must be a regular non-symlink file")
    path = path.resolve(strict=True)
    if not path.is_file() or path.is_symlink():
        raise ValueError("backup must be a regular non-symlink file")
    manifest = {
        "format": "fx-sqlite-backup-manifest-v1",
        "backup_file": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    target = path.with_name(path.name + ".manifest.json")
    temp = target.with_name(target.name + ".partial")
    if target.exists() or temp.exists() or target.is_symlink() or temp.is_symlink():
        raise FileExistsError("manifest destination already exists")
    try:
        with temp.open("x", encoding="utf-8") as stream:
            json.dump(manifest, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp, 0o600)
        os.replace(temp, target)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    return {"ok": True, "manifest": target.name, "sha256": manifest["sha256"], "size_bytes": manifest["size_bytes"]}


def verify(path: Path) -> dict:
    path = path.resolve(strict=False)
    manifest_path = path.with_name(path.name + ".manifest.json")
    try:
        if path.is_symlink() or manifest_path.is_symlink() or not path.is_file() or not manifest_path.is_file():
            return {"ok": False, "reason": "backup_or_manifest_missing_or_unsafe"}
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        valid = (data.get("format") == "fx-sqlite-backup-manifest-v1"
                 and data.get("backup_file") == path.name
                 and data.get("size_bytes") == path.stat().st_size
                 and data.get("sha256") == sha256_file(path))
        return {"ok": bool(valid), "reason": "verified" if valid else "checksum_or_metadata_mismatch",
                "sha256": sha256_file(path) if valid else None}
    except (OSError, ValueError, json.JSONDecodeError):
        return {"ok": False, "reason": "manifest_unreadable_or_invalid"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("backup", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        result = verify(args.backup) if args.verify else create(args.backup)
    except Exception as exc:
        result = {"ok": False, "error": type(exc).__name__}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
