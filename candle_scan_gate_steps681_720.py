"""Stages 681-720: read-only candle gate for supplied snapshots; fail closed."""
from __future__ import annotations
from typing import Any
from candle_integrity_bridge_steps641_680 import audit_snapshot_candles


def evaluate_scan_candle_gate(snapshot: Any, *, now_ms: int) -> dict[str, Any]:
    audit = audit_snapshot_candles(snapshot, now_ms=now_ms)
    return {
        "status": "PASS" if audit.get("status") == "PASS" else "WAIT",
        "analysis_permitted": audit.get("status") == "PASS",
        "audit": audit,
        "orders_sent": 0,
        "execution_enabled": False,
        "reason": "all_required_candles_valid" if audit.get("status") == "PASS" else "candle_evidence_incomplete",
    }
