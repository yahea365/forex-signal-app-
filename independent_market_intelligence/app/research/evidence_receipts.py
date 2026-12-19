"""Immutable source receipt ledger for independently auditable market evidence.

A receipt stores hashes and source timestamps, not raw market data. It proves what
the research collector claims to have captured; it does not authenticate a vendor.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import sqlite3
from typing import Any, Mapping


SCHEMA = """
CREATE TABLE IF NOT EXISTS evidence_receipts (
    receipt_id TEXT PRIMARY KEY,
    snapshot_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_record_id TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    content_sha256 TEXT NOT NULL CHECK(length(content_sha256) = 64),
    metadata_json TEXT NOT NULL,
    UNIQUE(snapshot_id, evidence_id, source_id, source_record_id, content_sha256)
);
CREATE INDEX IF NOT EXISTS idx_evidence_receipts_snapshot
ON evidence_receipts(snapshot_id, observed_at);
CREATE TRIGGER IF NOT EXISTS evidence_receipts_no_update
BEFORE UPDATE ON evidence_receipts BEGIN
    SELECT RAISE(ABORT, 'EVIDENCE_RECEIPTS_APPEND_ONLY');
END;
CREATE TRIGGER IF NOT EXISTS evidence_receipts_no_delete
BEFORE DELETE ON evidence_receipts BEGIN
    SELECT RAISE(ABORT, 'EVIDENCE_RECEIPTS_APPEND_ONLY');
END;
"""


def _aware_utc(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"MISSING_{field.upper()}")
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"INVALID_{field.upper()}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"TIMEZONE_REQUIRED_{field.upper()}")
    return parsed.astimezone(timezone.utc).isoformat()


class EvidenceReceiptStore:
    """Append-only receipt ledger; share the Shadow SQLite connection."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self.db = db
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    @staticmethod
    def _normalize(snapshot_id: str, receipt: Mapping[str, Any]) -> dict[str, Any]:
        required = ("evidence_id", "source_id", "source_record_id",
                    "observed_at", "captured_at", "content_sha256")
        missing = [key for key in required if receipt.get(key) in (None, "")]
        if not snapshot_id:
            missing.append("snapshot_id")
        if missing:
            raise ValueError("RECEIPT_FIELDS_MISSING:" + ",".join(missing))
        digest = str(receipt["content_sha256"]).lower()
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("INVALID_CONTENT_SHA256")
        observed = _aware_utc(receipt["observed_at"], "observed_at")
        captured = _aware_utc(receipt["captured_at"], "captured_at")
        snapshot_time = receipt.get("snapshot_time")
        if snapshot_time:
            snapshot = _aware_utc(snapshot_time, "snapshot_time")
            if datetime.fromisoformat(observed) > datetime.fromisoformat(snapshot):
                raise ValueError("RECEIPT_LOOKAHEAD_OBSERVATION")
            if datetime.fromisoformat(captured) > datetime.fromisoformat(snapshot):
                raise ValueError("RECEIPT_CAPTURE_AFTER_SNAPSHOT")
        identity = {
            "snapshot_id": str(snapshot_id),
            "evidence_id": str(receipt["evidence_id"]),
            "source_id": str(receipt["source_id"]),
            "source_record_id": str(receipt["source_record_id"]),
            "observed_at": observed,
            "captured_at": captured,
            "content_sha256": digest,
            "metadata": dict(receipt.get("metadata") or {}),
        }
        encoded = json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False)
        identity["receipt_id"] = "RCPT-" + sha256(encoded.encode()).hexdigest()
        identity["metadata_json"] = json.dumps(
            identity.pop("metadata"), sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return identity

    def record_receipt(self, snapshot_id: str, receipt: Mapping[str, Any]) -> bool:
        """Insert once; return False for exact duplicate; reject identity conflicts."""
        item = self._normalize(snapshot_id, receipt)
        values = (
            item["receipt_id"], item["snapshot_id"], item["evidence_id"],
            item["source_id"], item["source_record_id"], item["observed_at"],
            item["captured_at"], item["content_sha256"], item["metadata_json"],
        )
        existing = self.db.execute(
            "SELECT receipt_id FROM evidence_receipts WHERE receipt_id=?",
            (item["receipt_id"],),
        ).fetchone()
        if existing:
            return False
        self.db.execute(
            """INSERT INTO evidence_receipts
            (receipt_id,snapshot_id,evidence_id,source_id,source_record_id,
             observed_at,captured_at,content_sha256,metadata_json)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            values,
        )
        self.db.commit()
        return True

    def record_payload_receipt(
        self, snapshot_id: str, *, evidence_id: str, source_id: str,
        source_record_id: str, observed_at: str, captured_at: str,
        payload: bytes, snapshot_time: str, metadata: Mapping[str, Any] | None = None,
    ) -> bool:
        """Hash exact captured response bytes before persisting their receipt."""
        if not isinstance(payload, bytes) or not payload:
            raise ValueError("RAW_SOURCE_PAYLOAD_BYTES_REQUIRED")
        digest = sha256(payload).hexdigest()
        return self.record_receipt(snapshot_id, {
            "evidence_id": evidence_id, "source_id": source_id,
            "source_record_id": source_record_id, "observed_at": observed_at,
            "captured_at": captured_at, "content_sha256": digest,
            "snapshot_time": snapshot_time, "metadata": dict(metadata or {}),
        })

    def verify_content(self, receipt_id: str, payload: bytes) -> dict[str, Any]:
        """Compare a retained receipt digest with exact bytes supplied by caller."""
        if not isinstance(payload, bytes):
            raise ValueError("RAW_SOURCE_PAYLOAD_BYTES_REQUIRED")
        row = self.db.execute(
            "SELECT content_sha256 FROM evidence_receipts WHERE receipt_id=?",
            (receipt_id,),
        ).fetchone()
        if row is None:
            return {"found": False, "matches": False, "reason": "RECEIPT_NOT_FOUND"}
        actual = sha256(payload).hexdigest()
        matches = actual == row["content_sha256"]
        return {
            "found": True, "matches": matches,
            "expected_sha256": row["content_sha256"],
            "actual_sha256": actual,
            "reason": None if matches else "CONTENT_HASH_MISMATCH",
        }

    def verify_snapshot(self, snapshot_id: str, snapshot_time: str) -> dict[str, Any]:
        """Recheck receipt integrity/order against a caller-supplied snapshot boundary."""
        boundary = datetime.fromisoformat(_aware_utc(snapshot_time, "snapshot_time"))
        rows = self.db.execute(
            "SELECT * FROM evidence_receipts WHERE snapshot_id=? ORDER BY receipt_id",
            (snapshot_id,),
        ).fetchall()
        reasons: list[str] = []
        ids: set[str] = set()
        for row in rows:
            if row["evidence_id"] in ids:
                reasons.append("DUPLICATE_EVIDENCE_ID:" + row["evidence_id"])
            ids.add(row["evidence_id"])
            if datetime.fromisoformat(row["observed_at"]) > boundary:
                reasons.append("LOOKAHEAD_OBSERVATION:" + row["evidence_id"])
            if datetime.fromisoformat(row["captured_at"]) > boundary:
                reasons.append("CAPTURE_AFTER_SNAPSHOT:" + row["evidence_id"])
            if not re.fullmatch(r"[0-9a-f]{64}", row["content_sha256"]):
                reasons.append("INVALID_CONTENT_HASH:" + row["evidence_id"])
        return {
            "snapshot_id": snapshot_id,
            "receipt_count": len(rows),
            "passed": bool(rows) and not reasons,
            "reason_codes": reasons if rows else ["NO_SOURCE_RECEIPTS"],
            "receipt_ids": [row["receipt_id"] for row in rows],
            "raw_market_data_stored": False,
            "vendor_authenticity_proven": False,
        }
