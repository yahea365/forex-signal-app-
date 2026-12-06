#!/usr/bin/env python3
"""Credential-safe operational monitor for the single-replica cloud host."""
from __future__ import annotations
import json, os, shutil, subprocess, sys, urllib.error, urllib.request
from pathlib import Path
from urllib.parse import urlsplit
ROOT = Path(__file__).resolve().parents[1]

def run(command_runner=subprocess.run, opener=None, root: Path = ROOT, disk_free_floor_mb: int = 1024) -> dict:
    checks: dict[str, bool] = {}
    details: dict[str, str] = {}
    docker = shutil.which("docker") is not None
    checks["docker_available"] = docker
    if docker:
        try:
            proc = command_runner(["docker", "compose", "-f", str(root / "docker-compose.cloud.yml"), "ps", "--format", "json"],
                                  capture_output=True, text=True, timeout=15, cwd=str(root))
            rows = []
            raw = (proc.stdout or "").strip()
            if raw:
                try:
                    decoded = json.loads(raw)
                    rows = decoded if isinstance(decoded, list) else [decoded]
                except json.JSONDecodeError:
                    for line in raw.splitlines():
                        try:
                            item = json.loads(line)
                            rows.extend(item if isinstance(item, list) else [item])
                        except json.JSONDecodeError:
                            continue
            names = [str(x.get("Service", x.get("Name", ""))) for x in rows]
            checks["compose_services_present"] = proc.returncode == 0 and {"fx-app", "caddy"}.issubset(set(names))
            checks["single_replica"] = proc.returncode == 0 and len(rows) == 2
            checks["all_services_healthy"] = proc.returncode == 0 and all(str(x.get("State", "")).lower() == "running" and str(x.get("Health", "healthy")).lower() in {"healthy", ""} for x in rows)
        except Exception:
            checks.update(compose_services_present=False, single_replica=False, all_services_healthy=False)
    else:
        checks.update(compose_services_present=False, single_replica=False, all_services_healthy=False)
    env_path = root / ".env"
    checks["env_file_present"] = env_path.is_file()
    checks["env_permissions_private"] = env_path.is_file() and (env_path.stat().st_mode & 0o077) == 0
    try:
        free_mb = shutil.disk_usage(root).free // (1024 * 1024)
        checks["disk_headroom"] = free_mb >= disk_free_floor_mb
        details["disk_free_mb"] = str(free_mb)
    except OSError:
        checks["disk_headroom"] = False
    base = os.environ.get("FX_PUBLIC_BASE_URL", "").strip()
    parsed = urlsplit(base)
    checks["https_base_configured"] = parsed.scheme == "https" and bool(parsed.hostname)
    if checks["https_base_configured"]:
        if opener is None:
            opener = urllib.request.build_opener()
        for path, key, expected in (("/readyz", "public_readyz", 200), ("/api/health", "anonymous_api_denied", 401)):
            req = urllib.request.Request(base.rstrip("/") + path, headers={"Accept": "application/json"})
            try:
                with opener.open(req, timeout=8) as response:
                    code = response.status
            except urllib.error.HTTPError as exc:
                code = exc.code
            except Exception:
                code = 0
            checks[key] = code == expected
            details[key + "_status"] = str(code)
    else:
        checks.update(public_readyz=False, anonymous_api_denied=False)
    blockers = [k for k, v in checks.items() if not v]
    return {"status": "OPS_HEALTHY" if not blockers else "OPS_DEGRADED", "checks": checks,
            "details": details, "blockers": blockers, "secrets_values_exposed": False,
            "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0}

if __name__ == "__main__":
    result = run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] == "OPS_HEALTHY" else 3)
