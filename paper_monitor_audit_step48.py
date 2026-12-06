"""Step 48: append-only hash-chained paper-monitor audit journal (no trading)."""
from __future__ import annotations
import hashlib, json, os, time
from pathlib import Path
from typing import Any

_GENESIS = "0" * 64

class PaperMonitorAudit:
    def __init__(self, path: str | Path, *, clock_ms=None):
        self.path = Path(path)
        self._clock_ms = clock_ms or (lambda: int(time.time() * 1000))

    @staticmethod
    def _canonical(value: dict[str, Any]) -> bytes:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                          allow_nan=False).encode("utf-8")

    def _last_hash(self) -> str:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return _GENESIS
        last = None
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip(): last = json.loads(line)
        return last.get("entry_hash", _GENESIS) if isinstance(last, dict) else _GENESIS

    def append(self, *, symbol: str, status: str, reasons: list[str], metrics: dict[str, Any] | None = None) -> dict[str, Any]:
        normalized = symbol.strip().upper() if isinstance(symbol, str) else ""
        if normalized not in {"EURUSD", "GBPUSD"}: raise ValueError("unsupported symbol")
        if status not in {"HEALTHY", "WAIT", "ERROR"}: raise ValueError("invalid paper-monitor status")
        if not isinstance(reasons, list) or any(not isinstance(x, str) for x in reasons): raise ValueError("reasons must be strings")
        if metrics is not None and not isinstance(metrics, dict): raise ValueError("metrics must be an object")
        timestamp = self._clock_ms()
        if isinstance(timestamp, bool) or not isinstance(timestamp, int) or timestamp < 0: raise ValueError("invalid clock")
        previous = self._last_hash()
        body = {"schema_version": "1.0", "timestamp_utc_ms": timestamp, "symbol": normalized,
                "status": status, "reasons": sorted(set(reasons)), "metrics": metrics or {},
                "previous_hash": previous, "signal_eligible": False, "execution_enabled": False}
        digest = hashlib.sha256(self._canonical(body)).hexdigest()
        record = {**body, "entry_hash": digest}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(self._canonical(record).decode("utf-8") + "\n")
            handle.flush(); os.fsync(handle.fileno())
        return record

    def verify(self) -> dict[str, Any]:
        previous, count = _GENESIS, 0
        if not self.path.exists(): return {"valid": True, "entries": 0}
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip(): continue
                    record = json.loads(line)
                    digest = record.pop("entry_hash")
                    if record.get("previous_hash") != previous: return {"valid": False, "entries": count, "reason": "CHAIN_LINK_MISMATCH"}
                    expected = hashlib.sha256(self._canonical(record)).hexdigest()
                    if digest != expected: return {"valid": False, "entries": count, "reason": "ENTRY_HASH_MISMATCH"}
                    previous, count = digest, count + 1
            return {"valid": True, "entries": count, "last_hash": previous}
        except (OSError, ValueError, KeyError, TypeError):
            return {"valid": False, "entries": count, "reason": "JOURNAL_UNREADABLE_OR_INVALID"}
