#!/usr/bin/env python3
"""Create/verify a consistent SQLite online backup for the cloud single replica."""
from __future__ import annotations
import argparse, os, sqlite3, sys
from pathlib import Path
from datetime import datetime, timezone
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from operational_storage import database_path

def backup(destination: Path) -> dict:
    source = database_path()
    if not source.is_file():
        raise FileNotFoundError("database is not present")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() == destination.resolve():
        raise ValueError("backup destination must differ from source")
    with sqlite3.connect(source, timeout=15) as src, sqlite3.connect(destination, timeout=15) as dst:
        src.backup(dst)
        integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        destination.unlink(missing_ok=True)
        raise sqlite3.DatabaseError("backup integrity check failed")
    return {"ok": True, "integrity": integrity, "bytes": destination.stat().st_size,
            "created_at": datetime.now(timezone.utc).isoformat(), "database": "sqlite-online-backup"}

def verify(path: Path) -> dict:
    if not path.is_file(): return {"ok": False, "integrity": "missing"}
    uri = path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=10) as con:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        tables = sorted(r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'"))
    return {"ok": integrity == "ok", "integrity": integrity, "tables": tables}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("backup", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    import json
    result = verify(args.backup) if args.verify else backup(args.backup)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result.get("ok") else 2)
