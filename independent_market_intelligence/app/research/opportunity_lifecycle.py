"""Append-only candidate lifecycle and opportunity-supply audit.

Research/shadow only: stores what the central system proposed and how it was
handled, without suppressing candidates or enabling delivery/execution.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Iterable


FAMILIES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")
STATES = ("PROPOSED", "ACCEPTED", "REJECTED", "WATCHLIST", "BLOCKED",
          "EXPIRED", "MISSED", "WEAK_ACCEPTED", "CLOSED")


@dataclass(frozen=True)
class LifecycleEvent:
    event_id: str
    opportunity_id: str
    candidate_id: str
    family: str
    symbol: str
    session: str
    regime: str
    news_state: str
    timeframe: str
    snapshot_id: str
    event_time: str
    state: str
    reason_code: str
    source_ids: tuple[str, ...]
    outcome_bps: float | None = None
    outcome_is_oos: bool = False
    outcome_closed: bool = False

    def validate(self) -> None:
        if self.family not in FAMILIES:
            raise ValueError("Unknown independent family")
        if self.state not in STATES:
            raise ValueError("Unknown lifecycle state")
        required = (self.event_id, self.opportunity_id, self.candidate_id,
                    self.symbol, self.session, self.regime, self.news_state,
                    self.timeframe, self.snapshot_id, self.event_time,
                    self.reason_code)
        if not all(required) or not self.source_ids:
            raise ValueError("Lifecycle event missing context, identity, reason or provenance")
        if self.outcome_bps is not None and not (self.outcome_is_oos and self.outcome_closed):
            raise ValueError("Outcome metrics require explicitly closed OOS evidence")


class OpportunityLifecycleStore:
    """Append-only SQLite store with latest-state and event-history reports."""

    def __init__(self, connection: sqlite3.Connection):
        self.db = connection
        self.db.execute("""CREATE TABLE IF NOT EXISTS opportunity_lifecycle (
            event_id TEXT PRIMARY KEY, opportunity_id TEXT NOT NULL,
            candidate_id TEXT NOT NULL, family TEXT NOT NULL, symbol TEXT NOT NULL,
            session TEXT NOT NULL, regime TEXT NOT NULL, news_state TEXT NOT NULL,
            timeframe TEXT NOT NULL, snapshot_id TEXT NOT NULL, event_time TEXT NOT NULL,
            state TEXT NOT NULL, reason_code TEXT NOT NULL, source_ids_json TEXT NOT NULL,
            outcome_bps REAL, outcome_is_oos INTEGER NOT NULL, outcome_closed INTEGER NOT NULL
        )""")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_lifecycle_context ON opportunity_lifecycle(family,symbol,session,regime,news_state,timeframe)")
        self.db.commit()

    def append(self, event: LifecycleEvent) -> bool:
        event.validate()
        try:
            self.db.execute("""INSERT INTO opportunity_lifecycle VALUES
                (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (event.event_id, event.opportunity_id, event.candidate_id, event.family,
                 event.symbol, event.session, event.regime, event.news_state,
                 event.timeframe, event.snapshot_id, event.event_time, event.state,
                 event.reason_code, json.dumps(event.source_ids), event.outcome_bps,
                 int(event.outcome_is_oos), int(event.outcome_closed)))
            self.db.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def report(self, *, family: str | None = None, symbol: str | None = None,
               session: str | None = None, regime: str | None = None,
               news_state: str | None = None, timeframe: str | None = None) -> dict:
        filters = {"family": family, "symbol": symbol, "session": session,
                   "regime": regime, "news_state": news_state, "timeframe": timeframe}
        where = " AND ".join(f"{key}=?" for key, value in filters.items() if value is not None)
        params = tuple(value for value in filters.values() if value is not None)
        query = "SELECT * FROM opportunity_lifecycle" + ((" WHERE " + where) if where else "")
        rows = [dict(row) for row in self.db.execute(query, params).fetchall()]
        # Keep all lifecycle events for traceability; current state is latest timestamp/event id.
        latest: dict[str, dict] = {}
        for row in rows:
            previous = latest.get(row["opportunity_id"])
            if previous is None or (row["event_time"], row["event_id"]) > (previous["event_time"], previous["event_id"]):
                latest[row["opportunity_id"]] = row
        counts: dict[str, int] = {}
        reason_counts: dict[str, int] = {}
        context_counts: dict[str, dict[str, int]] = {}
        for row in latest.values():
            counts[row["state"]] = counts.get(row["state"], 0) + 1
            if row["state"] in ("REJECTED", "BLOCKED", "EXPIRED"):
                reason_counts[row["reason_code"]] = reason_counts.get(row["reason_code"], 0) + 1
            key = "|".join((row["family"], row["symbol"], row["session"],
                            row["regime"], row["news_state"], row["timeframe"]))
            context_counts.setdefault(key, {})
            context_counts[key][row["state"]] = context_counts[key].get(row["state"], 0) + 1
        scored = [row for row in latest.values()
                  if row["outcome_bps"] is not None and row["outcome_is_oos"] and row["outcome_closed"]]
        rejected = [row for row in scored if row["state"] in ("REJECTED", "BLOCKED", "EXPIRED", "MISSED")]
        accepted = [row for row in scored if row["state"] in ("ACCEPTED", "WEAK_ACCEPTED")]
        return {
            "event_count": len(rows), "unique_opportunities": len(latest),
            "latest_state_counts": counts, "reason_counts": reason_counts,
            "context_counts": context_counts,
            "closed_oos_scored_n": len(scored),
            "rejected_or_missed_closed_oos_n": len(rejected),
            "rejected_or_missed_mean_oos_bps": (sum(r["outcome_bps"] for r in rejected)/len(rejected) if rejected else None),
            "accepted_closed_oos_n": len(accepted),
            "accepted_mean_oos_bps": (sum(r["outcome_bps"] for r in accepted)/len(accepted) if accepted else None),
            "events": rows, "diagnostic_only": True, "candidate_suppression_enabled": False,
            "signal_delivery_enabled": False, "trade_execution_enabled": False,
        }
