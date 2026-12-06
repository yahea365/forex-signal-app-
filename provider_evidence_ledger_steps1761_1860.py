"""Offline durable audit ledger for provider evidence (stages 1761-1860).

SQLite-backed, append-only hash chain with strict event allowlist and idempotency.
No network, secrets, order execution, or deployment behavior is provided.
"""
from __future__ import annotations
import hashlib
import json
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any, Mapping

_ALLOWED_TYPES = {"provider_check", "freshness_result", "schema_result", "staging_review"}
_ALLOWED_FIELDS = {
    "provider_check": {"provider", "status", "evidence_id"},
    "freshness_result": {"provider", "status", "age_ms"},
    "schema_result": {"provider", "status", "schema_version"},
    "staging_review": {"status", "review_id"},
}
_GENESIS = "0" * 64


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _valid_text(value: Any, pattern: str, max_len: int = 120) -> bool:
    return isinstance(value, str) and len(value) <= max_len and re.fullmatch(pattern, value) is not None


class ProviderEvidenceLedger:
    """Append-only local SQLite ledger; caller controls filesystem permissions/backups."""
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._lock = threading.RLock()
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("""CREATE TABLE IF NOT EXISTS evidence (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL UNIQUE,
                event_type TEXT NOT NULL,
                occurred_at_ms INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                previous_hash TEXT NOT NULL,
                record_hash TEXT NOT NULL UNIQUE
            )""")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level="IMMEDIATE")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def _clean(event_type: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        if event_type not in _ALLOWED_TYPES or not isinstance(payload, Mapping):
            raise ValueError("unsupported_event")
        allowed = _ALLOWED_FIELDS[event_type]
        if set(payload) - allowed or not {"status"}.issubset(payload):
            raise ValueError("payload_fields_invalid")
        clean = dict(payload)
        if clean.get("status") not in {"PASS", "WAIT", "FAIL"}:
            raise ValueError("invalid_status")
        if "provider" in clean and clean["provider"] not in {"tiingo", "dxy", "news"}:
            raise ValueError("invalid_provider")
        for key in ("evidence_id", "review_id", "schema_version"):
            if key in clean and not _valid_text(clean[key], r"[A-Za-z0-9._:-]{3,80}"):
                raise ValueError("invalid_identifier")
        if "age_ms" in clean and (isinstance(clean["age_ms"], bool) or
                                  not isinstance(clean["age_ms"], int) or clean["age_ms"] < 0):
            raise ValueError("invalid_age")
        return clean

    def append(self, event_id: str, event_type: str, occurred_at_ms: int,
               payload: Mapping[str, Any]) -> dict[str, Any]:
        if not _valid_text(event_id, r"[A-Za-z0-9_-]{12,96}"):
            raise ValueError("invalid_event_id")
        if isinstance(occurred_at_ms, bool) or not isinstance(occurred_at_ms, int) or occurred_at_ms < 0:
            raise ValueError("invalid_timestamp")
        clean = self._clean(event_type, payload)
        payload_json = _canonical(clean).decode("utf-8")
        with self._lock, self._connect() as db:
            existing = db.execute("SELECT seq, record_hash, event_type, occurred_at_ms, payload_json FROM evidence WHERE event_id=?", (event_id,)).fetchone()
            if existing:
                if existing[2:] != (event_type, occurred_at_ms, payload_json):
                    raise ValueError("idempotency_key_conflict")
                return {"status": "DUPLICATE", "seq": existing[0], "record_hash": existing[1]}
            previous = db.execute("SELECT record_hash FROM evidence ORDER BY seq DESC LIMIT 1").fetchone()
            prev_hash = previous[0] if previous else _GENESIS
            body = {"event_id": event_id, "event_type": event_type,
                    "occurred_at_ms": occurred_at_ms, "payload_json": payload_json,
                    "previous_hash": prev_hash}
            record_hash = hashlib.sha256(_canonical(body)).hexdigest()
            cur = db.execute("INSERT INTO evidence(event_id,event_type,occurred_at_ms,payload_json,previous_hash,record_hash) VALUES(?,?,?,?,?,?)",
                             (event_id, event_type, occurred_at_ms, payload_json, prev_hash, record_hash))
            return {"status": "APPENDED", "seq": cur.lastrowid, "record_hash": record_hash}

    def verify(self) -> dict[str, Any]:
        with self._lock, self._connect() as db:
            rows = db.execute("SELECT seq,event_id,event_type,occurred_at_ms,payload_json,previous_hash,record_hash FROM evidence ORDER BY seq").fetchall()
        previous = _GENESIS
        for expected_seq, row in enumerate(rows, start=1):
            seq, event_id, event_type, ts, payload_json, prev_hash, stored_hash = row
            if seq != expected_seq or prev_hash != previous:
                return {"status": "FAIL", "reason": "chain_link_invalid", "seq": seq}
            try:
                payload = json.loads(payload_json)
                if _canonical(payload).decode("utf-8") != payload_json:
                    raise ValueError
                self._clean(event_type, payload)
                body = {"event_id": event_id, "event_type": event_type,
                        "occurred_at_ms": ts, "payload_json": payload_json,
                        "previous_hash": prev_hash}
                actual = hashlib.sha256(_canonical(body)).hexdigest()
            except (ValueError, TypeError, json.JSONDecodeError):
                return {"status": "FAIL", "reason": "record_invalid", "seq": seq}
            if actual != stored_hash:
                return {"status": "FAIL", "reason": "record_hash_invalid", "seq": seq}
            previous = stored_hash
        return {"status": "PASS", "records": len(rows), "head_hash": previous}

    def summary(self) -> dict[str, Any]:
        with self._lock, self._connect() as db:
            count = db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
            types = dict(db.execute("SELECT event_type,COUNT(*) FROM evidence GROUP BY event_type").fetchall())
        return {"records": count, "by_type": types,
                "execution_enabled": False, "deployment_allowed": False, "orders_sent": 0}
