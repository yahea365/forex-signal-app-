import sqlite3
from pathlib import Path
from app import operational_storage as ops

def test_storage_status_creates_and_checks_persistent_database(tmp_path, monkeypatch):
    db = tmp_path / "state.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db))
    assert ops.storage_status()["ok"] is True
    assert ops.storage_status()["ok"] is True
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM operational_probe").fetchone()[0] == 2

def test_storage_status_fails_closed_when_parent_is_file(tmp_path, monkeypatch):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x")
    monkeypatch.setenv("FX_APP_DB_PATH", str(blocker / "db.sqlite3"))
    result = ops.storage_status()
    assert result["ok"] is False
    assert result["database"] == "unavailable"

def test_backup_and_verify_integrity(tmp_path, monkeypatch):
    db = tmp_path / "source.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db))
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE sample(value TEXT)")
        con.execute("INSERT INTO sample VALUES ('persisted')")
    target = tmp_path / "backups" / "snapshot.sqlite3"
    assert ops.backup_database(target)["ok"] is True
    result = ops.verify_backup(target)
    assert result["ok"] is True
    assert "sample" in result["tables"]
    with sqlite3.connect(target) as con:
        assert con.execute("SELECT value FROM sample").fetchone()[0] == "persisted"

def test_backup_refuses_overwrite_source(tmp_path, monkeypatch):
    db = tmp_path / "source.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db))
    sqlite3.connect(db).close()
    try:
        ops.backup_database(db)
        assert False, "expected refusal"
    except ValueError:
        pass

def test_verify_missing_or_corrupt_backup(tmp_path):
    assert ops.verify_backup(tmp_path / "missing.db")["ok"] is False
    bad = tmp_path / "bad.db"
    bad.write_text("not sqlite")
    assert ops.verify_backup(bad)["ok"] is False

def test_log_redaction_masks_credentials():
    text = "Authorization: Bearer abcdef123 api_key=SECRET123 token=XYZ"
    cleaned = ops.redact_log_text(text)
    assert "abcdef123" not in cleaned
    assert "SECRET123" not in cleaned
    assert "XYZ" not in cleaned

def test_liveness_and_readiness_are_distinct(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.api_server import app
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "ready.sqlite3"))
    client = TestClient(app)
    assert client.get("/healthz").json() == {"ok": True}
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"ok": True, "probe": "readiness"}



def test_railway_storage_requires_database_inside_attached_volume(tmp_path, monkeypatch):
    db = tmp_path / "data" / "fx.sqlite3"
    mount = tmp_path / "data"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db))
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "project")
    monkeypatch.setenv("RAILWAY_VOLUME_MOUNT_PATH", str(mount))
    result = ops.storage_status()
    assert result["ok"] is True
    assert result["persistence_verified"] is True
    assert result["railway_volume_attached"] is True


def test_railway_storage_blocks_persistence_claim_without_volume(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "data" / "fx.sqlite3"))
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "project")
    monkeypatch.delenv("RAILWAY_VOLUME_MOUNT_PATH", raising=False)
    result = ops.storage_status()
    assert result["ok"] is True
    assert result["persistence_verified"] is False
    assert result["railway_volume_attached"] is False
