from datetime import datetime, timezone
import importlib.util, json, os, sqlite3, stat
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

def test_backup_retention_keeps_recent_and_prunes_only_verified(tmp_path, monkeypatch):
    db = tmp_path / "source.sqlite3"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY)")
        con.execute("INSERT INTO sample VALUES (1)")
    backup_mod = load("cloud_db_backup")
    monkeypatch.setattr(backup_mod, "database_path", lambda: db)
    retention = load("cloud_backup_retention")
    monkeypatch.setattr(retention, "backup", backup_mod.backup)
    monkeypatch.setattr(retention, "verify", backup_mod.verify)
    out = tmp_path / "backups"
    out.mkdir()
    for i in range(3):
        p = out / f"fx-app-2026010{i+1}T000000Z.sqlite3"
        with sqlite3.connect(p) as con:
            con.execute("CREATE TABLE old (id INTEGER)")
    result = retention.run(out, keep=2)
    assert result["ok"] and result["integrity"] == "ok"
    # Legacy backups without a checksum manifest are retained, never pruned blindly.
    assert len(list(out.glob("fx-app-*.sqlite3"))) == 4
    created = out / result["backup"]
    assert (out / (result["backup"] + ".manifest.json")).is_file()
    assert stat.S_IMODE(created.stat().st_mode) == 0o600

def test_backup_retention_rejects_unsafe_retention(tmp_path):
    mod = load("cloud_backup_retention")
    try:
        mod.run(tmp_path, keep=1)
    except ValueError:
        pass
    else:
        assert False, "retention below two must fail"

def test_release_evidence_gate_blocks_missing_owner_approval():
    mod = load("cloud_release_evidence_gate")
    now = datetime.now(timezone.utc)
    doc = {"evidence_created_at": now.isoformat(),
           "ops_monitor": {"status": "OPS_HEALTHY"},
           "external_preflight": {"status": "EXTERNAL_PREFLIGHT_PASS"},
           "staging_acceptance": {"secure_flow_passed": True},
           "backup_verify": {"ok": True}, "restore_drill": {"ok": True}}
    result = mod.evaluate(doc, now)
    assert result["status"] == "BLOCKED"
    assert "owner_approval_recorded" in result["blockers"]
    assert result["deployment_allowed"] is False and result["orders_sent"] == 0

def test_release_evidence_gate_requires_fresh_evidence_and_all_gates():
    mod = load("cloud_release_evidence_gate")
    now = datetime.now(timezone.utc)
    doc = {"evidence_created_at": now.isoformat(), "owner_approval": True,
           "ops_monitor": {"status": "OPS_HEALTHY"},
           "external_preflight": {"status": "EXTERNAL_PREFLIGHT_PASS"},
           "staging_acceptance": {"secure_flow_passed": True},
           "backup_verify": {"ok": True}, "restore_drill": {"ok": True}}
    assert mod.evaluate(doc, now)["status"] == "READY_FOR_OWNER_REVIEW"
    doc["evidence_created_at"] = "2020-01-01T00:00:00+00:00"
    assert mod.evaluate(doc, now)["status"] == "BLOCKED"

def test_ops_monitor_fails_closed_without_docker_or_url(tmp_path, monkeypatch):
    mod = load("cloud_ops_monitor")
    monkeypatch.setattr(mod.shutil, "which", lambda _: None)
    monkeypatch.delenv("FX_PUBLIC_BASE_URL", raising=False)
    result = mod.run(root=tmp_path)
    assert result["status"] == "OPS_DEGRADED"
    assert "docker_available" in result["blockers"]
    assert result["deployment_allowed"] is False

def test_ops_monitor_does_not_expose_env_contents(tmp_path, monkeypatch):
    mod = load("cloud_ops_monitor")
    env = tmp_path / ".env"; env.write_text("FX_ADMIN_PASSWORD=not-for-output\n")
    env.chmod(0o600)
    monkeypatch.setattr(mod.shutil, "which", lambda _: None)
    monkeypatch.delenv("FX_PUBLIC_BASE_URL", raising=False)
    result = mod.run(root=tmp_path)
    assert "not-for-output" not in json.dumps(result)
    assert result["checks"]["env_permissions_private"] is True
