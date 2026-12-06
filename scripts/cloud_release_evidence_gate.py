#!/usr/bin/env python3
"""Fail-closed gate for owner-collected cloud staging evidence; never deploys."""
from __future__ import annotations
import argparse, json, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

REQUIRED = ("ops_monitor", "external_preflight", "staging_acceptance", "backup_verify", "restore_drill")

def evaluate(document: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    checks = {}
    blockers = []
    created = document.get("evidence_created_at")
    try:
        timestamp = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            raise ValueError("timezone required")
        checks["evidence_fresh_24h"] = timedelta(0) <= now - timestamp <= timedelta(hours=24)
    except (TypeError, ValueError):
        checks["evidence_fresh_24h"] = False
    for name in REQUIRED:
        item = document.get(name)
        checks[name] = isinstance(item, dict) and item.get("status") in {
            "OPS_HEALTHY", "EXTERNAL_PREFLIGHT_PASS", "STAGING_SECURE_FLOW_PASS", "BACKUP_VERIFY_PASS", "RESTORE_DRILL_PASS"
        }
        if name == "staging_acceptance":
            checks[name] = isinstance(item, dict) and item.get("secure_flow_passed") is True
        if name in {"backup_verify", "restore_drill"}:
            checks[name] = isinstance(item, dict) and item.get("ok") is True
        if not checks[name]:
            blockers.append(name)
    if not checks["evidence_fresh_24h"]:
        blockers.append("evidence_fresh_24h")
    checks["owner_approval_recorded"] = document.get("owner_approval") is True
    if not checks["owner_approval_recorded"]:
        blockers.append("owner_approval_recorded")
    ready = all(checks.values())
    return {"status": "READY_FOR_OWNER_REVIEW" if ready else "BLOCKED",
            "checks": checks, "blockers": blockers, "deployment_allowed": False,
            "execution_enabled": False, "orders_sent": 0,
            "note": "این ابزار فقط شواهد را ارزیابی می‌کند؛ استقرار یا معامله را فعال نمی‌کند."}

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    try:
        document = json.loads(args.evidence.read_text(encoding="utf-8"))
        if not isinstance(document, dict):
            raise ValueError("evidence must be an object")
        result = evaluate(document)
    except Exception as exc:
        print(json.dumps({"status": "BLOCKED", "error": type(exc).__name__, "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "READY_FOR_OWNER_REVIEW" else 3

if __name__ == "__main__":
    raise SystemExit(main())
