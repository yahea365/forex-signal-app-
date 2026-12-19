"""Persist normalized central-brain audit records and report metadata coverage.

This integration is research-only. Incomplete records are reported, never
completed by guessing; only records meeting the event-store schema are persisted.
"""
from __future__ import annotations

from collections import Counter
import sqlite3
from typing import Any, Mapping

from .central_shadow_adapter import normalize_central_result
from .shadow_event_store import ShadowEventStore
from .evidence_receipts import EvidenceReceiptStore

COVERAGE_FIELDS = (
    "family", "symbol", "session", "regime", "snapshot_id",
    "event_time", "news_state", "timeframe", "source_ids",
)


def ingest_central_shadow_result(
    store: ShadowEventStore,
    central_result: Mapping[str, Any],
    *,
    snapshot_id: str | None = None,
    snapshot_timestamp: str | None = None,
    symbol: str | None = None,
    session: str | None = None,
    regime: str | None = None,
) -> dict[str, Any]:
    """Normalize, validate and persist decision/candidate records in shadow mode."""
    receipt_store = EvidenceReceiptStore(store.db)
    receipt_results: list[dict[str, Any]] = []
    receipt_snapshots: dict[str, str] = {}
    normalized = normalize_central_result(
        central_result, snapshot_id=snapshot_id,
        snapshot_timestamp=snapshot_timestamp, symbol=symbol,
        session=session, regime=regime,
    )
    persisted: list[dict[str, Any]] = []
    missing_counts: Counter[str] = Counter()
    coverage: Counter[str] = Counter()
    family_counts: Counter[str] = Counter()
    for row in normalized:
        family_counts[row["family"]] += 1
        if row.get("snapshot_id") and row.get("snapshot_timestamp"):
            receipt_snapshots[str(row["snapshot_id"])] = str(row["snapshot_timestamp"])
        for observation in row.get("source_observations", ()):
            try:
                receipt = dict(observation)
                receipt["snapshot_time"] = row.get("snapshot_timestamp")
                raw_payload = receipt.pop("raw_payload", None)
                if isinstance(raw_payload, bytes):
                    inserted = receipt_store.record_payload_receipt(
                        row.get("snapshot_id") or "",
                        evidence_id=str(receipt.get("evidence_id") or ""),
                        source_id=str(receipt.get("source_id") or ""),
                        source_record_id=str(receipt.get("source_record_id") or ""),
                        observed_at=receipt.get("observed_at"),
                        captured_at=receipt.get("captured_at"),
                        payload=raw_payload,
                        snapshot_time=row.get("snapshot_timestamp"),
                        metadata=receipt.get("metadata"),
                    )
                else:
                    inserted = receipt_store.record_receipt(row.get("snapshot_id") or "", receipt)
                receipt_results.append({
                    "candidate_id": row["candidate_id"],
                    "evidence_id": receipt.get("evidence_id"),
                    "persisted": inserted,
                    "reason": None if inserted else "DUPLICATE_RECEIPT",
                })
            except (TypeError, ValueError, sqlite3.Error) as exc:
                receipt_results.append({
                    "candidate_id": row["candidate_id"],
                    "evidence_id": observation.get("evidence_id") if isinstance(observation, Mapping) else None,
                    "persisted": False,
                    "reason": str(exc),
                })
        missing = [field for field in COVERAGE_FIELDS if not row.get(field)]
        for field in missing:
            missing_counts[field] += 1
        for field in COVERAGE_FIELDS:
            if row.get(field):
                coverage[field] += 1
        # The store requires identity, timestamp, full context and source lineage.
        if missing:
            persisted.append({
                "candidate_id": row["candidate_id"], "persisted": False,
                "reason": "INCOMPLETE_PROVENANCE_OR_CONTEXT",
                "missing_fields": missing,
            })
            continue
        event = {
            "event_id": row["event_id"], "event_type": "CENTRAL_DECISION",
            "family": row["family"], "symbol": row["symbol"],
            "session": row["session"], "regime": row["regime"],
            "snapshot_id": row["snapshot_id"], "candidate_id": row["candidate_id"],
            "event_time": row["event_time"], "source_ids": row["source_ids"],
            "payload": {
                "snapshot_timestamp": row["snapshot_timestamp"],
                "source_observations": [
                    {key: value for key, value in item.items() if key != "raw_payload"}
                    for item in row.get("source_observations", ())
                ],
                "news_state": row["news_state"], "timeframe": row["timeframe"],
                "candle_open_time": row.get("candle_open_time"),
                "candle_close_time": row.get("candle_close_time"),
                "side": row.get("side"), "disposition": row.get("disposition"),
                "reason": row.get("reason"), "source_path": row.get("source_path"),
                "shadow_only": True, "delivery_enabled": False,
                "execution_enabled": False,
            },
        }
        try:
            ok = store.record_event(event)
        except (TypeError, ValueError) as exc:
            persisted.append({"candidate_id": row["candidate_id"],
                             "persisted": False, "reason": str(exc)})
        else:
            persisted.append({"candidate_id": row["candidate_id"],
                             "persisted": ok,
                             "reason": None if ok else "DUPLICATE_EVENT_ID"})
    total = len(normalized)
    receipt_audits = [
        receipt_store.verify_snapshot(sid, snapshot_time)
        for sid, snapshot_time in sorted(receipt_snapshots.items())
    ]
    return {
        "normalized_candidates": total,
        "persisted_candidates": sum(bool(item["persisted"]) for item in persisted),
        "candidate_results": persisted,
        "source_receipt_results": receipt_results,
        "source_receipts_persisted": sum(bool(item["persisted"]) for item in receipt_results),
        "source_receipt_audits": receipt_audits,
        "family_counts": dict(family_counts),
        "metadata_coverage_counts": dict(coverage),
        "metadata_missing_counts": dict(missing_counts),
        "metadata_complete_count": sum(not item.get("missing_fields") for item in persisted),
        "shadow_only": True, "signal_delivery_enabled": False,
        "trade_execution_enabled": False, "automatic_tool_switch_enabled": False,
    }
