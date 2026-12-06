from __future__ import annotations
import importlib.util
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_script(name: str):
    path = ROOT / "scripts" / name
    spec = importlib.util.spec_from_file_location("test_" + name.replace(".", "_"), path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_restore_drill_performs_isolated_restore_and_preserves_source(tmp_path, monkeypatch):
    module = load_script("cloud_restore_drill.py")
    source = tmp_path / "live.sqlite3"
    with sqlite3.connect(source) as con:
        con.execute("CREATE TABLE trades (id INTEGER PRIMARY KEY, label TEXT NOT NULL)")
        con.executemany("INSERT INTO trades(label) VALUES (?)", [("alpha",), ("beta",)])
    monkeypatch.setattr(module, "database_path", lambda: source)
    import operational_storage
    monkeypatch.setattr(operational_storage, "database_path", lambda: source)
    result = module.run()
    assert result["status"] == "PASS"
    assert result["restore_verified"] is True
    assert result["schema_fingerprint_match"] is True
    assert result["table_row_counts_match"] is True
    assert result["source_unchanged"] is True
    with sqlite3.connect(source) as con:
        assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 2


def test_restore_drill_blocks_corrupt_source(tmp_path, monkeypatch):
    module = load_script("cloud_restore_drill.py")
    source = tmp_path / "corrupt.sqlite3"
    source.write_bytes(b"not a sqlite database")
    monkeypatch.setattr(module, "database_path", lambda: source)
    import operational_storage
    monkeypatch.setattr(operational_storage, "database_path", lambda: source)
    result = module.run()
    assert result["status"] == "BLOCKED"
    assert result["source_modified"] is False


def test_backup_manifest_detects_tampering(tmp_path):
    module = load_script("cloud_backup_manifest.py")
    backup = tmp_path / "backup.sqlite3"
    backup.write_bytes(b"sqlite-backup-test-content")
    created = module.create(backup)
    assert created["ok"] is True
    assert module.verify(backup)["ok"] is True
    backup.write_bytes(b"tampered")
    checked = module.verify(backup)
    assert checked["ok"] is False
    assert checked["reason"] == "checksum_or_metadata_mismatch"


def test_backup_manifest_rejects_symlink(tmp_path):
    module = load_script("cloud_backup_manifest.py")
    real = tmp_path / "real.sqlite3"
    real.write_bytes(b"content")
    link = tmp_path / "link.sqlite3"
    link.symlink_to(real)
    try:
        module.create(link)
    except (ValueError, OSError):
        pass
    else:
        raise AssertionError("symlink backup should be rejected")


def test_retention_creates_manifest(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import cloud_db_backup
    module = load_script("cloud_backup_retention.py")
    source = tmp_path / "source.sqlite3"
    with sqlite3.connect(source) as con:
        con.execute("CREATE TABLE sample (value TEXT)")
        con.execute("INSERT INTO sample VALUES ('safe')")
    monkeypatch.setattr(cloud_db_backup, "database_path", lambda: source)
    first = module.run(tmp_path / "backups", keep=2)
    assert first["ok"] is True
    first_path = tmp_path / "backups" / first["backup"]
    assert first_path.with_name(first_path.name + ".manifest.json").is_file()
    manifest = load_script("cloud_backup_manifest.py")
    assert manifest.verify(first_path)["ok"] is True
