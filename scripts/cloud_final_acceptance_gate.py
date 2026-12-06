#!/usr/bin/env python3
"""Final cloud gate: requires existing staging proof plus verified offsite DR evidence.

This produces owner-review readiness only. It never enables deployment or trading.
"""
from __future__ import annotations
import argparse, hashlib, json
from datetime import datetime, timezone, timedelta
from pathlib import Path


def evaluate(document: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    blockers = []
    checks = {}
    dr = document.get("offsite_dr_evidence")
    checks["offsite_dr_evidence_present"] = isinstance(dr, dict) and dr.get("format") == "fx-offsite-dr-evidence-v1"
    if checks["offsite_dr_evidence_present"]:
        backup, restore = dr.get("backup", {}), dr.get("restore", {})
        checks["offsite_backup_verified"] = backup.get("status") == "OFFSITE_BACKUP_VERIFIED" and backup.get("remote_bytes_verified") is True and backup.get("manifest_verified") is True
        checks["offsite_restore_verified"] = restore.get("status") == "OFFSITE_RESTORE_VERIFIED" and restore.get("manifest_verified") is True and restore.get("production_database_modified") is False
        checks["backup_restore_same_artifact"] = backup.get("backup") == restore.get("backup") and isinstance(backup.get("sha256"), str) and len(backup.get("sha256", "")) == 64 and int(backup.get("bytes") or 0) > 0
        checks["evidence_redacted"] = dr.get("remote_target_redacted") is True and dr.get("secrets_values_exposed") is False
        try:
            created = datetime.fromisoformat(str(dr.get("created_at")).replace("Z", "+00:00"))
            checks["dr_evidence_fresh_30d"] = created.tzinfo is not None and timedelta(0) <= now - created <= timedelta(days=30)
        except (TypeError, ValueError):
            checks["dr_evidence_fresh_30d"] = False
        try:
            raw = dict(dr)
            supplied = raw.pop("evidence_sha256", None)
            canonical = json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            checks["dr_evidence_hash_valid"] = isinstance(supplied, str) and hashlib.sha256(canonical).hexdigest() == supplied
        except (TypeError, ValueError):
            checks["dr_evidence_hash_valid"] = False
    else:
        for name in ("offsite_backup_verified", "offsite_restore_verified", "backup_restore_same_artifact", "evidence_redacted", "dr_evidence_fresh_30d", "dr_evidence_hash_valid"):
            checks[name] = False
    checks["external_staging_passed"] = document.get("external_staging_passed") is True
    checks["monitoring_alerts_configured"] = document.get("monitoring_alerts_configured") is True
    checks["owner_approval"] = document.get("owner_approval") is True
    for name, passed in checks.items():
        if not passed:
            blockers.append(name)
    ready = not blockers
    return {"status": "READY_FOR_OWNER_REVIEW" if ready else "BLOCKED",
            "checks": checks, "blockers": blockers,
            "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0,
            "note": "این دروازه فقط آمادگی بازبینی مالک را اعلام می‌کند؛ استقرار عمومی یا معامله را فعال نمی‌کند."}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    try:
        doc = json.loads(args.evidence.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            raise ValueError("evidence_must_be_object")
        result = evaluate(doc)
    except Exception as exc:
        result = {"status": "BLOCKED", "reason": type(exc).__name__, "deployment_allowed": False,
                  "execution_enabled": False, "orders_sent": 0}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "READY_FOR_OWNER_REVIEW" else 3

if __name__ == "__main__":
    raise SystemExit(main())
