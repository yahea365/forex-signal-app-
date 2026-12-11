"""Append-only JSONL decision trace with atomic single-record writes."""
from __future__ import annotations
import json, os, threading, time
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
class DecisionTrace:
    def __init__(self, path: str | None = None):
        self.path = Path(path or os.path.join(os.environ.get("ELIA_QUANT_LOG_DIR","/data/logs"),"decision-trace.jsonl"))
    def record(self, payload: dict[str, Any]) -> dict[str, Any]:
        row = {"timestamp_ms":int(time.time()*1000),"execution_enabled":False,**payload}
        self.path.parent.mkdir(parents=True,exist_ok=True)
        encoded=json.dumps(row,ensure_ascii=False,separators=(",",":"),allow_nan=False)
        with _LOCK:
            with self.path.open("a",encoding="utf-8") as stream:
                stream.write(encoded+"\\n")
                stream.flush()
        return row
    def tail(self, limit: int = 100) -> list[dict[str, Any]]:
        limit=max(1,min(int(limit),500))
        if not self.path.is_file(): return []
        rows=self.path.read_text(encoding="utf-8").splitlines()[-limit:]
        result=[]
        for row in rows:
            try: result.append(json.loads(row))
            except (ValueError,TypeError): continue
        return result
