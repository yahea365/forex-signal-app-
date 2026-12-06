#!/usr/bin/env python3
"""Non-destructive SQLite backup -> isolated restore -> logical comparison drill."""
from __future__ import annotations
import hashlib
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from operational_storage import database_path, backup_database, verify_backup


def _logical_fingerprint(path: Path) -> dict:
    """Return a deterministic schema/row-count fingerprint without exposing row data."""
    uri = path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=10) as con:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        objects = con.execute(
            "SELECT type, name, COALESCE(sql, '') FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        tables = [name for kind, name, _ in objects if kind == "table"]
        counts = {}
        for table in tables:
            # Names come from sqlite_master, then are quoted as SQL identifiers.
            quoted = '"' + table.replace('"', '""') + '"'
            counts[table] = int(con.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])
    schema_blob = json.dumps(objects, ensure_ascii=False, separators=(",", ":"), sort_keys=False).encode()
    return {
        "integrity": integrity,
        "schema_sha256": hashlib.sha256(schema_blob).hexdigest(),
        "table_row_counts": counts,
    }


def run() -> dict:
    source = database_path()
    if not source.is_file():
        return {"status": "BLOCKED", "reason": "source_database_missing", "source_modified": False}
    try:
        before = _logical_fingerprint(source)
        if before["integrity"] != "ok":
            return {"status": "BLOCKED", "reason": "source_integrity_failed", "source_modified": False}
        with tempfile.TemporaryDirectory(prefix="fx-restore-drill-") as temp:
            root = Path(temp)
            backup = root / "backup.sqlite3"
            restored = root / "restored.sqlite3"
            made = backup_database(backup)
            backup_check = verify_backup(backup)
            # Perform a real SQLite restore into a separate scratch database.
            with sqlite3.connect(backup, timeout=10) as src, sqlite3.connect(restored, timeout=10) as dst:
                src.backup(dst)
                restore_integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
            restored_check = verify_backup(restored)
            after = _logical_fingerprint(source)
            restored_fingerprint = _logical_fingerprint(restored)
            same_source = before == after
            same_restore = before == restored_fingerprint
            ok = bool(made.get("ok") and backup_check.get("ok") and restored_check.get("ok")
                      and restore_integrity == "ok" and same_source and same_restore)
            return {
                "status": "PASS" if ok else "BLOCKED",
                "backup_bytes": made.get("bytes", 0),
                "backup_integrity": backup_check.get("integrity"),
                "restore_integrity": restore_integrity,
                "restore_verified": restored_check.get("ok"),
                "schema_fingerprint_match": same_restore,
                "table_row_counts_match": before["table_row_counts"] == restored_fingerprint["table_row_counts"],
                "source_unchanged": same_source,
                "source_modified": not same_source,
                "temporary_artifacts_removed": True,
                "note": "بازیابی واقعی در دیتابیس موقت محلی انجام شد؛ میزبان ابری یا نسخه off-host را اثبات نمی‌کند.",
                "deployment_allowed": False,
                "execution_enabled": False,
                "orders_sent": 0,
            }
    except (OSError, sqlite3.Error, ValueError) as exc:
        return {"status": "BLOCKED", "reason": type(exc).__name__, "source_modified": False,
                "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0}


if __name__ == "__main__":
    result = run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] == "PASS" else 2)
