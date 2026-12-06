"""Step 111: durable, hash-chained forward-paper observation store.

Research/audit storage only. It never creates signals or submits orders.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any
import json
import math
import os

GENESIS = "0" * 64
ALLOWED_SYMBOLS = {"EUR/USD", "GBP/USD"}
ALLOWED_STATUSES = {"WAIT", "CANDIDATE", "INVALID_DATA", "EXPIRED", "CANCELLED"}


def _canonical(value: dict[str, Any]) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _digest(payload: dict[str, Any]) -> str:
    return sha256(_canonical(payload)).hexdigest()


class ForwardPaperStore:
    """Append-only JSONL store with sequence numbers and a tamper-evident hash chain."""
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        audit = self.verify()
        self._count = audit["count"]
        self._last_hash = audit["last_hash"]
        self._last_ts = audit["last_timestamp_ms"]
        self._ids = set(audit["observation_ids"])

    def append(self, *, observation_id: str, timestamp_ms: int, symbol: str,
               status: str, candidate_fingerprint: str,
               data_quality: str = "UNKNOWN", note: str = "") -> dict[str, Any]:
        if not isinstance(observation_id, str) or not observation_id.strip() or observation_id in self._ids:
            raise ValueError("observation_id must be unique and non-empty")
        if isinstance(timestamp_ms, bool) or not isinstance(timestamp_ms, int) or timestamp_ms <= 0:
            raise ValueError("timestamp_ms must be a positive integer")
        if self._last_ts is not None and timestamp_ms < self._last_ts:
            raise ValueError("observations must be chronological")
        if symbol not in ALLOWED_SYMBOLS:
            raise ValueError("unsupported symbol")
        if status not in ALLOWED_STATUSES:
            raise ValueError("unsupported status")
        if not isinstance(candidate_fingerprint, str) or len(candidate_fingerprint) != 64 or any(c not in "0123456789abcdef" for c in candidate_fingerprint):
            raise ValueError("candidate_fingerprint must be a lowercase SHA-256 hex digest")
        if data_quality not in {"VALID", "STALE", "INVALID", "UNKNOWN"}:
            raise ValueError("unsupported data_quality")
        if not isinstance(note, str) or len(note) > 1000:
            raise ValueError("note must be text no longer than 1000 characters")
        if status == "CANDIDATE" and data_quality != "VALID":
            raise ValueError("CANDIDATE requires VALID data quality")
        payload = {
            "schema_version": 1, "sequence": self._count + 1,
            "observation_id": observation_id, "timestamp_ms": timestamp_ms,
            "timestamp_utc": datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc).isoformat(),
            "symbol": symbol, "status": status, "candidate_fingerprint": candidate_fingerprint,
            "data_quality": data_quality, "note": note,
            "previous_hash": self._last_hash,
        }
        row = {**payload, "record_hash": _digest(payload)}
        line = _canonical(row) + b"\n"
        # Exclusive creation of each append is not guaranteed across processes; caller must use one writer.
        with self.path.open("ab") as stream:
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())
        self._count += 1
        self._last_ts = timestamp_ms
        self._last_hash = row["record_hash"]
        self._ids.add(observation_id)
        return row

    def verify(self) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        if self.path.exists():
            raw = self.path.read_bytes()
            if raw and not raw.endswith(b"\n"):
                raise ValueError("ledger has an incomplete trailing record")
            for line_number, line in enumerate(raw.splitlines(), 1):
                try:
                    row = json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                    raise ValueError(f"invalid JSON at line {line_number}") from exc
                if not isinstance(row, dict):
                    raise ValueError(f"invalid record at line {line_number}")
                payload = {k: v for k, v in row.items() if k != "record_hash"}
                if row.get("record_hash") != _digest(payload):
                    raise ValueError(f"record hash mismatch at line {line_number}")
                expected_seq = len(rows) + 1
                expected_prev = rows[-1]["record_hash"] if rows else GENESIS
                if row.get("sequence") != expected_seq or row.get("previous_hash") != expected_prev:
                    raise ValueError(f"broken sequence/hash chain at line {line_number}")
                if row.get("symbol") not in ALLOWED_SYMBOLS or row.get("status") not in ALLOWED_STATUSES:
                    raise ValueError(f"invalid symbol/status at line {line_number}")
                if rows and row.get("timestamp_ms", 0) < rows[-1].get("timestamp_ms", 0):
                    raise ValueError(f"timestamp regression at line {line_number}")
                if any(old["observation_id"] == row.get("observation_id") for old in rows):
                    raise ValueError(f"duplicate observation id at line {line_number}")
                rows.append(row)
        return {"valid": True, "count": len(rows),
                "last_hash": rows[-1]["record_hash"] if rows else GENESIS,
                "last_timestamp_ms": rows[-1]["timestamp_ms"] if rows else None,
                "observation_ids": [r["observation_id"] for r in rows],
                "orders_sent": 0, "execution_enabled": False}
