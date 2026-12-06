from __future__ import annotations
import importlib.util
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent

def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module

def test_compose_topology_is_private_and_single_replica():
    data = yaml.safe_load((ROOT / "docker-compose.cloud.yml").read_text())
    assert set(data["services"]) == {"fx-app", "caddy", "backup-runner", "restore-runner"}
    app = data["services"]["fx-app"]
    assert "ports" not in app and app["expose"] == ["8765"]
    assert app["read_only"] is True
    assert "ALL" in app["cap_drop"]
    assert app["networks"] == ["app_private"]
    assert data["networks"]["app_private"]["internal"] is True
    assert set(data["services"]["caddy"]["ports"]) >= {"80:80", "443:443"}
    backup = data["services"]["backup-runner"]
    assert backup["profiles"] == ["backup"] and backup["read_only"] is True
    assert backup["volumes"][0].endswith(":ro") and backup["volumes"][1].endswith(":ro")
    assert "ports" not in backup and backup["cap_drop"] == ["ALL"]
    restore = data["services"]["restore-runner"]
    assert restore["profiles"] == ["restore"] and restore["read_only"] is True
    assert restore["volumes"][0] == "fx_backup_data:/backups"
    assert restore["volumes"][1].endswith(":ro") and "ports" not in restore

def test_bootstrap_generates_local_secret_file_without_overwrite(tmp_path, monkeypatch, capsys):
    module = load_script("bootstrap_cloud_env")
    target = tmp_path / ".env"
    monkeypatch.setattr(module, "TARGET", target)
    answers = iter(["fx.example.com", "owner-admin"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert module.main() == 0
    content = target.read_text()
    assert target.stat().st_mode & 0o777 == 0o600
    assert "FX_PUBLIC_BASE_URL=https://fx.example.com" in content
    assert "FX_AUTH_SECRET=" in content and "FX_ADMIN_PASSWORD=" in content
    assert "TIINGO_API_TOKEN=" in content
    first_password = [x.split("=", 1)[1] for x in content.splitlines() if x.startswith("FX_ADMIN_PASSWORD=")][0]
    assert len(first_password) >= 14
    assert module.main() == 2

def test_bootstrap_rejects_bad_domain(tmp_path, monkeypatch):
    module = load_script("bootstrap_cloud_env")
    monkeypatch.setattr(module, "TARGET", tmp_path / ".env")
    monkeypatch.setattr("builtins.input", lambda _: "https://bad.example/path")
    assert module.main() == 2
    assert not (tmp_path / ".env").exists()

def test_cloud_preflight_does_not_claim_deployment_or_expose_secrets(tmp_path, monkeypatch):
    module = load_script("cloud_preflight")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module.shutil, "which", lambda _: None)
    (tmp_path / "deploy/cloud").mkdir(parents=True)
    (tmp_path / "deploy/cloud/Caddyfile").write_text("example.com {}")
    (tmp_path / "docker-compose.cloud.yml").write_text("services: {}")
    (tmp_path / ".env").write_text("FX_DOMAIN=fx.example.com\nFX_PUBLIC_BASE_URL=https://fx.example.com\nFX_AUTH_SECRET=" + "a"*48 + "\nFX_ADMIN_USERNAME=owner\nFX_ADMIN_PASSWORD=" + "b"*20 + "\nFX_ALLOWED_HOSTS=fx.example.com\nFX_ALLOWED_ORIGINS=https://fx.example.com\nFX_TRUST_PROXY_TLS=true\n")
    result = module.run()
    assert result["checks"]["auth_secret_strength"] is True
    assert result["checks"]["origin_allowlist_matches_https"] is True
    assert result["deployment_allowed"] is False
    assert result["execution_enabled"] is False and result["orders_sent"] == 0
    assert "a"*48 not in str(result)

def test_backup_and_restore_verifier_round_trip(tmp_path, monkeypatch):
    module = load_script("cloud_db_backup")
    source = tmp_path / "source.sqlite3"
    backup = tmp_path / "backup.sqlite3"
    import sqlite3
    with sqlite3.connect(source) as con:
        con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY)")
        con.execute("INSERT INTO sessions VALUES ('session-1')")
    monkeypatch.setattr(module, "database_path", lambda: source)
    result = module.backup(backup)
    assert result["ok"] and result["integrity"] == "ok"
    checked = module.verify(backup)
    assert checked["ok"] and "sessions" in checked["tables"]
