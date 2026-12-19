"""Append-only persistence for detected research needs, inventions and evaluations.

The registry is deliberately research-only. It deduplicates identical evidence,
preserves every distinct evaluation bundle, and has no production promotion path.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict, is_dataclass
from enum import Enum
from typing import Any, Mapping

from .invention_cycle import EvaluationResult, Invention, NeedSignal


def _jsonable(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return _jsonable(asdict(value))
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    return value


def _canonical(value: Any) -> str:
    return json.dumps(_jsonable(value), sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


class InventionRegistry:
    """SQLite registry with immutable identity rows and append-only evaluation history."""

    def __init__(self, connection: sqlite3.Connection):
        self.db = connection
        self.db.execute("""CREATE TABLE IF NOT EXISTS research_cycles (
            cycle_id TEXT PRIMARY KEY, payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS research_needs (
            need_id TEXT PRIMARY KEY, payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL, first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS research_inventions (
            invention_id TEXT PRIMARY KEY, payload_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL, first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS invention_evaluations (
            evaluation_id TEXT PRIMARY KEY, invention_id TEXT NOT NULL,
            evidence_bundle_id TEXT NOT NULL, evidence_hash TEXT NOT NULL,
            status TEXT NOT NULL, reason_codes_json TEXT NOT NULL,
            metrics_json TEXT NOT NULL, sample_size INTEGER NOT NULL,
            payload_json TEXT NOT NULL, evaluated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(invention_id) REFERENCES research_inventions(invention_id)
        )""")
        self.db.execute("""CREATE INDEX IF NOT EXISTS idx_invention_evaluations_lookup
            ON invention_evaluations(invention_id, evidence_bundle_id)""")
        self.db.commit()

    def register_cycle(self, cycle: Mapping[str, Any]) -> bool:
        cycle_id = str(cycle.get("cycle_id", "")).strip()
        if not cycle_id:
            raise ValueError("CYCLE_ID_REQUIRED")
        payload_json = _canonical(cycle)
        digest = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        existing = self.db.execute(
            "SELECT payload_hash FROM research_cycles WHERE cycle_id=?", (cycle_id,)
        ).fetchone()
        if existing:
            if existing[0] != digest:
                raise ValueError("CYCLE_IDENTITY_COLLISION")
            return False
        self.db.execute(
            "INSERT INTO research_cycles(cycle_id,payload_hash,payload_json) VALUES(?,?,?)",
            (cycle_id, digest, payload_json),
        )
        self.db.commit()
        return True

    def register_need(self, need: NeedSignal) -> bool:
        need.validate()
        payload = _jsonable(need)
        payload_json = _canonical(payload)
        digest = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        existing = self.db.execute(
            "SELECT payload_hash FROM research_needs WHERE need_id=?", (need.need_id,)
        ).fetchone()
        if existing:
            if existing[0] != digest:
                raise ValueError("NEED_IDENTITY_COLLISION")
            return False
        self.db.execute(
            "INSERT INTO research_needs(need_id,payload_hash,payload_json) VALUES(?,?,?)",
            (need.need_id, digest, payload_json),
        )
        self.db.commit()
        return True

    def register_invention(self, invention: Invention) -> bool:
        invention.validate()
        payload = _jsonable(invention)
        payload_json = _canonical(payload)
        digest = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        existing = self.db.execute(
            "SELECT payload_hash FROM research_inventions WHERE invention_id=?",
            (invention.invention_id,),
        ).fetchone()
        if existing:
            if existing[0] != digest:
                raise ValueError("INVENTION_IDENTITY_COLLISION")
            return False
        for need_id in invention.need_ids:
            if not self.db.execute(
                "SELECT 1 FROM research_needs WHERE need_id=?", (need_id,)
            ).fetchone():
                raise ValueError(f"UNREGISTERED_NEED:{need_id}")
        self.db.execute(
            "INSERT INTO research_inventions(invention_id,payload_hash,payload_json) VALUES(?,?,?)",
            (invention.invention_id, digest, payload_json),
        )
        self.db.commit()
        return True

    def record_evaluation(self, invention_id: str, evidence_bundle_id: str,
                          evidence: Mapping[str, Any], result: EvaluationResult) -> bool:
        if not evidence_bundle_id or not evidence_bundle_id.strip():
            raise ValueError("EVIDENCE_BUNDLE_ID_REQUIRED")
        if result.invention_id != invention_id:
            raise ValueError("EVALUATION_INVENTION_MISMATCH")
        if not self.db.execute(
            "SELECT 1 FROM research_inventions WHERE invention_id=?", (invention_id,)
        ).fetchone():
            raise ValueError("UNKNOWN_INVENTION")
        evidence_hash = _digest(evidence)
        result_hash = _digest({
            "status": result.status.value, "gates": result.gates,
            "reason_codes": result.reason_codes, "metrics": result.metrics,
            "sample_size": result.sample_size,
        })
        evaluation_id = hashlib.sha256(
            f"{invention_id}|{evidence_bundle_id}|{evidence_hash}|{result_hash}".encode("utf-8")
        ).hexdigest()
        payload = {
            "invention_id": invention_id,
            "evidence_bundle_id": evidence_bundle_id,
            "evidence_hash": evidence_hash,
            "status": result.status.value,
            "gates": _jsonable(result.gates),
            "reason_codes": list(result.reason_codes),
            "metrics": _jsonable(result.metrics),
            "sample_size": result.sample_size,
            "research_only": True,
            "production_promotion": False,
        }
        try:
            self.db.execute("""INSERT INTO invention_evaluations(
                evaluation_id,invention_id,evidence_bundle_id,evidence_hash,status,
                reason_codes_json,metrics_json,sample_size,payload_json
            ) VALUES(?,?,?,?,?,?,?,?,?)""", (
                evaluation_id, invention_id, evidence_bundle_id, evidence_hash,
                result.status.value, _canonical(list(result.reason_codes)),
                _canonical(result.metrics), int(result.sample_size), _canonical(payload),
            ))
            self.db.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def counts(self) -> dict[str, int]:
        return {
            "cycles": int(self.db.execute("SELECT COUNT(*) FROM research_cycles").fetchone()[0]),
            "needs": int(self.db.execute("SELECT COUNT(*) FROM research_needs").fetchone()[0]),
            "inventions": int(self.db.execute("SELECT COUNT(*) FROM research_inventions").fetchone()[0]),
            "evaluations": int(self.db.execute("SELECT COUNT(*) FROM invention_evaluations").fetchone()[0]),
        }

    def evaluation_history(self, invention_id: str) -> list[dict[str, Any]]:
        rows = self.db.execute("""SELECT payload_json FROM invention_evaluations
            WHERE invention_id=? ORDER BY evaluated_at,evaluation_id""", (invention_id,))
        return [json.loads(row[0]) for row in rows]
