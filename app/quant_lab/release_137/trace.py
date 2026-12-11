"""Append-only JSONL decision trace with atomic single-record writes."""
from __future__ import annotations
import json, math, os, threading, time
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()

def _safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)

class DecisionTrace:
    def __init__(self, path: str | None = None):
        self.path = Path(path or os.path.join(os.environ.get("ELIA_QUANT_LOG_DIR", "/data/logs"), "decision-trace.jsonl"))

    def record(self, payload: dict[str, Any]) -> dict[str, Any]:
        row = _safe({"timestamp_ms": int(time.time() * 1000), "execution_enabled": False, **payload})
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            encoded = json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            with _LOCK:
                with self.path.open("a", encoding="utf-8") as stream:
                    stream.write(encoded + "\n")
                    stream.flush()
            return row
        except OSError as exc:
            return {**row, "trace_state": "WRITE_FAILED", "trace_error": type(exc).__name__}

    def tail(self, limit: int = 100) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        if not self.path.is_file():
            return []
        try:
            rows = self.path.read_text(encoding="utf-8").splitlines()[-limit:]
        except OSError:
            return []
        result = []
        for row in rows:
            try:
                result.append(json.loads(row))
            except (ValueError, TypeError):
                continue
        return result
