"""Operational storage checks and SQLite backup helpers; no trading functionality."""
from __future__ import annotations
import os, re, sqlite3
from pathlib import Path
from datetime import datetime, timezone

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "fx_app_history.sqlite3"

def database_path() -> Path:
    return Path(os.environ.get("FX_APP_DB_PATH", str(DEFAULT_DB))).expanduser()

def storage_status() -> dict:
    path = database_path()
    railway_runtime = any(os.environ.get(key) for key in (
        "RAILWAY_PUBLIC_DOMAIN", "RAILWAY_SERVICE_ID", "RAILWAY_PROJECT_ID",
        "RAILWAY_ENVIRONMENT_NAME",
    ))
    mount_raw = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "").strip()
    persistent_volume = False
    if mount_raw:
        try:
            mount = Path(mount_raw).expanduser().resolve()
            persistent_volume = path.resolve().is_relative_to(mount)
        except (OSError, ValueError):
            persistent_volume = False
    persistence_verified = persistent_volume if railway_runtime else True
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path, timeout=5) as con:
            con.execute("CREATE TABLE IF NOT EXISTS operational_probe (id INTEGER PRIMARY KEY, checked_at TEXT NOT NULL)")
            con.execute("INSERT INTO operational_probe(checked_at) VALUES (?)", (datetime.now(timezone.utc).isoformat(),))
            con.execute("DELETE FROM operational_probe WHERE id NOT IN (SELECT id FROM operational_probe ORDER BY id DESC LIMIT 5)")
            integrity = con.execute("PRAGMA quick_check").fetchone()[0]
        return {"ok": integrity == "ok", "database": "available", "integrity": integrity,\n                "persistence_verified": persistence_verified,\n                "railway_volume_attached": persistent_volume if railway_runtime else None,\n                "database_path": str(path)}
    except (OSError, sqlite3.Error):
        return {"ok": False, "database": "unavailable", "integrity": "not_checked",\n                "persistence_verified": persistence_verified,\n                "railway_volume_attached": persistent_volume if railway_runtime else None,\n                "database_path": str(path)}

def backup_database(destination: str | Path) -> dict:
    source, target = database_path(), Path(destination).expanduser()
    if source.resolve() == target.resolve():
        raise ValueError("backup destination must differ from source")
    if not source.exists():
        raise FileNotFoundError("source database does not exist")
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source, timeout=10) as src, sqlite3.connect(target, timeout=10) as dst:
        src.backup(dst)
        integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        target.unlink(missing_ok=True)
        raise sqlite3.DatabaseError("backup integrity check failed")
    return {"ok": True, "integrity": integrity, "bytes": target.stat().st_size}

def verify_backup(path: str | Path) -> dict:
    candidate = Path(path).expanduser()
    if not candidate.is_file():
        return {"ok": False, "integrity": "missing"}
    try:
        uri = candidate.resolve().as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=5) as con:
            integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {"ok": integrity == "ok", "integrity": integrity, "tables": sorted(tables)}
    except sqlite3.Error:
        return {"ok": False, "integrity": "invalid"}

_SECRET_PATTERNS = [
    (re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[^\s,;]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(\b(?:api[_-]?key|token|password|secret)=)[^&\s]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(\b(?:sk|pk)_[A-Za-z0-9_-]{12,}\b)"), "[REDACTED]"),
]
def redact_log_text(value: object) -> str:
    text = str(value)
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text[:4000]
