"""Fail-closed temporal provenance checks for research snapshot evidence."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping


def _parse_aware(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def build_temporal_evidence_manifest(
    snapshot_time: Any, source_observations: Any
) -> dict[str, Any]:
    """Build a manifest only from explicit source-level observation records.

    This is a structural adapter, not a timestamp generator: it never substitutes
    event_time, candle-close time, ingestion time, or wall-clock time for observed_at.
    Invalid or absent fields are preserved so the downstream audit fails closed.
    """
    records = list(source_observations) if isinstance(source_observations, (list, tuple)) else source_observations
    return {"snapshot_time": snapshot_time, "records": records}


def audit_temporal_evidence(manifest: Mapping[str, Any] | None) -> dict[str, Any]:
    """Require every referenced observation to be timestamped no later than its snapshot."""
    if not isinstance(manifest, Mapping):
        return {"passed": False, "reason_codes": ["TEMPORAL_MANIFEST_MISSING"],
                "checked_records": 0}
    snapshot = _parse_aware(manifest.get("snapshot_time"))
    if snapshot is None:
        return {"passed": False, "reason_codes": ["INVALID_OR_TIMEZONE_NAIVE_SNAPSHOT_TIME"],
                "checked_records": 0}
    records = manifest.get("records")
    if not isinstance(records, list) or not records:
        return {"passed": False, "reason_codes": ["TEMPORAL_EVIDENCE_RECORDS_MISSING"],
                "checked_records": 0}
    reasons: list[str] = []
    seen: set[str] = set()
    checked = 0
    for index, record in enumerate(records):
        if not isinstance(record, Mapping):
            reasons.append(f"INVALID_TEMPORAL_RECORD:{index}")
            continue
        evidence_id = str(record.get("evidence_id", "")).strip()
        source_id = str(record.get("source_id", "")).strip()
        observed = _parse_aware(record.get("observed_at"))
        if not evidence_id or not source_id or observed is None:
            reasons.append(f"INCOMPLETE_TEMPORAL_PROVENANCE:{index}")
            continue
        if evidence_id in seen:
            reasons.append(f"DUPLICATE_EVIDENCE_ID:{evidence_id}")
            continue
        seen.add(evidence_id)
        checked += 1
        if observed > snapshot:
            reasons.append(f"LOOKAHEAD_EVIDENCE:{evidence_id}")
    return {"passed": not reasons and checked == len(records),
            "reason_codes": reasons, "checked_records": checked,
            "snapshot_time_utc": snapshot.isoformat(),
            "lookahead_detected": any(code.startswith("LOOKAHEAD_EVIDENCE:") for code in reasons)}
