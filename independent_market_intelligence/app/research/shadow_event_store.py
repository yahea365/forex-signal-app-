"""SQLite-backed append-only Shadow event and outcome persistence.

This is a local/research store interface, not connected to any broker or live feed.
Only validated closed OOS outcomes are admitted to performance tables.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Mapping

from .shadow_adaptation import ShadowOutcome, ShadowPerformanceLedger


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS shadow_events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    family TEXT NOT NULL,
    symbol TEXT NOT NULL,
    session TEXT NOT NULL,
    regime TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL,
    event_time TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    source_ids_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow_outcomes (
    outcome_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    family TEXT NOT NULL,
    symbol TEXT NOT NULL,
    session TEXT NOT NULL,
    regime TEXT NOT NULL,
    tool_id TEXT NOT NULL,
    entry_time TEXT NOT NULL,
    exit_time TEXT NOT NULL,
    result TEXT NOT NULL,
    gross_return_bps REAL NOT NULL,
    spread_bps REAL NOT NULL,
    commission_bps REAL NOT NULL,
    slippage_bps REAL NOT NULL,
    swap_bps REAL NOT NULL,
    net_return_bps REAL NOT NULL,
    is_oos INTEGER NOT NULL CHECK(is_oos = 1),
    closed INTEGER NOT NULL CHECK(closed = 1),
    preregistration_id TEXT NOT NULL,
    source_ids_json TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_outcomes_context_tool
ON shadow_outcomes(family, symbol, session, regime, tool_id);
CREATE TABLE IF NOT EXISTS opportunity_audit (
    opportunity_id TEXT PRIMARY KEY,
    family TEXT NOT NULL,
    symbol TEXT NOT NULL,
    session TEXT NOT NULL,
    regime TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    source_candidate_id TEXT NOT NULL,
    disposition TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    later_outcome_bps REAL,
    outcome_is_oos INTEGER NOT NULL DEFAULT 0,
    closed INTEGER NOT NULL DEFAULT 0,
    source_ids_json TEXT NOT NULL
);
"""


class ShadowEventStore:
    def __init__(self, path: str | Path = "shadow_research.sqlite3") -> None:
        self.path = str(path)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    def record_event(self, event: Mapping[str, Any]) -> bool:
        required = ("event_id", "event_type", "family", "symbol", "session",
                    "regime", "snapshot_id", "candidate_id", "event_time", "source_ids")
        if not all(event.get(k) for k in required):
            raise ValueError("Shadow event requires full identity, context, time, and provenance")
        if event["family"] not in ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT"):
            raise ValueError("Unknown family")
        try:
            self.db.execute("""INSERT INTO shadow_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (event["event_id"], event["event_type"], event["family"], event["symbol"],
                 event["session"], event["regime"], event["snapshot_id"], event["candidate_id"],
                 event["event_time"], json.dumps(event.get("payload", {}), sort_keys=True),
                 json.dumps(event["source_ids"])))
            self.db.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def record_outcome(self, outcome: ShadowOutcome) -> bool:
        outcome.validate()
        values = (outcome.outcome_id, outcome.candidate_id, outcome.snapshot_id,
            outcome.family, outcome.symbol, outcome.session, outcome.regime, outcome.tool_id,
            outcome.entry_time, outcome.exit_time, outcome.result, outcome.gross_return_bps,
            outcome.spread_bps, outcome.commission_bps, outcome.slippage_bps, outcome.swap_bps,
            outcome.net_return_bps, int(outcome.is_oos), int(outcome.closed),
            outcome.preregistration_id, json.dumps(outcome.source_ids))
        try:
            self.db.execute("""INSERT INTO shadow_outcomes (
                outcome_id,candidate_id,snapshot_id,family,symbol,session,regime,tool_id,
                entry_time,exit_time,result,gross_return_bps,spread_bps,commission_bps,
                slippage_bps,swap_bps,net_return_bps,is_oos,closed,preregistration_id,source_ids_json
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", values)
            self.db.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def load_ledger(self) -> ShadowPerformanceLedger:
        ledger = ShadowPerformanceLedger()
        rows = self.db.execute("SELECT * FROM shadow_outcomes ORDER BY recorded_at, outcome_id")
        for r in rows:
            outcome = ShadowOutcome(
                outcome_id=r["outcome_id"], candidate_id=r["candidate_id"],
                snapshot_id=r["snapshot_id"], family=r["family"], symbol=r["symbol"],
                session=r["session"], regime=r["regime"], tool_id=r["tool_id"],
                entry_time=r["entry_time"], exit_time=r["exit_time"], result=r["result"],
                gross_return_bps=r["gross_return_bps"], spread_bps=r["spread_bps"],
                commission_bps=r["commission_bps"], slippage_bps=r["slippage_bps"],
                swap_bps=r["swap_bps"], is_oos=bool(r["is_oos"]), closed=bool(r["closed"]),
                preregistration_id=r["preregistration_id"],
                source_ids=tuple(json.loads(r["source_ids_json"])))
            ledger.record(outcome)
        return ledger

    def event_count(self, family: str | None = None) -> int:
        if family is None:
            return int(self.db.execute("SELECT COUNT(*) FROM shadow_events").fetchone()[0])
        return int(self.db.execute("SELECT COUNT(*) FROM shadow_events WHERE family=?", (family,)).fetchone()[0])

    def outcome_count(self, family: str | None = None) -> int:
        if family is None:
            return int(self.db.execute("SELECT COUNT(*) FROM shadow_outcomes").fetchone()[0])
        return int(self.db.execute("SELECT COUNT(*) FROM shadow_outcomes WHERE family=?", (family,)).fetchone()[0])
