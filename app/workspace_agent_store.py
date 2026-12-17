"""Isolated persistence for ELIA Workspace Agent research cards.

This table is deliberately separate from the core signal lifecycle and cannot
create, update, or execute ELIA QUANT trading signals.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ALLOWED_SYMBOLS = {"EURUSD", "GBPUSD", "USDJPY"}
ALLOWED_CARDS = {"SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT"}


def _db_path() -> str:
    return os.environ.get("FX_APP_DB_PATH", "/data/fx_app_history.sqlite3")


def _connect():
    path = _db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS workspace_agent_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            generated_at_ms INTEGER NOT NULL,
            received_at_ms INTEGER NOT NULL,
            status TEXT NOT NULL,
            cards_json TEXT NOT NULL,
            payload_json TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_workspace_agent_latest ON workspace_agent_snapshots(id DESC)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_workspace_agent_run_unique ON workspace_agent_snapshots(run_id)")
    return conn


@contextmanager
def _connection():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def save_workspace_agent_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Workspace Agent payload must be an object.")
    cards = payload.get("cards")
    if not isinstance(cards, list) or len(cards) > 24:
        raise ValueError("Workspace Agent cards must be a bounded list.")
    clean = []
    seen = set()
    for card in cards:
        if not isinstance(card, dict):
            continue
        symbol = str(card.get("symbol") or "").upper()
        card_type = str(card.get("card_type") or "").upper()
        if symbol not in ALLOWED_SYMBOLS or card_type not in ALLOWED_CARDS:
            continue
        key = (symbol, card_type)
        if key in seen:
            continue
        seen.add(key)
        # Enforce the research-only contract at the persistence boundary.
        clean.append({
            **card,
            "symbol": symbol,
            "card_type": card_type,
            "evidence_state": "RESEARCH_ONLY",
            "decision": "OBSERVE_ONLY",
            "execution_enabled": False,
        })
    if len(clean) != len(cards) or len(clean) not in {0, 4, 8, 12, 16, 20, 24}:
        # Worker sends exactly four slots per symbol; partial symbol coverage is
        # allowed, but duplicate/unsupported cards are never silently accepted.
        if len(clean) != len(cards):
            raise ValueError("Workspace Agent card identity or uniqueness check failed.")
    run_id = int(payload.get("run_id") or 0)
    if run_id <= 0:
        raise ValueError("Workspace Agent run_id must be a positive integer.")
    generated_at_ms = int(payload.get("generated_at_ms") or int(time.time() * 1000))
    if generated_at_ms <= 0:
        raise ValueError("Workspace Agent generated_at_ms must be positive.")
    status = str(payload.get("status") or "PARTIAL")[:32]
    signal_reviews = payload.get("signal_reviews") if isinstance(payload.get("signal_reviews"), list) else []
    if len(signal_reviews) > 100 or any(not isinstance(item, dict) for item in signal_reviews):
        raise ValueError("Workspace Agent signal reviews are invalid.")
    normalized = {
        "contract_version": "elia-workspace-cards.v1",
        "run_id": run_id,
        "generated_at_ms": generated_at_ms,
        "status": status,
        "cards": clean,
        "signal_reviews": signal_reviews,
        "execution_enabled": False,
    }
    encoded = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > 256_000:
        raise ValueError("Workspace Agent payload exceeds 256 KB.")
    with _connection() as conn:
        conn.execute(
            "INSERT INTO workspace_agent_snapshots(run_id,generated_at_ms,received_at_ms,status,cards_json,payload_json) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(run_id) DO UPDATE SET generated_at_ms=excluded.generated_at_ms, "
            "received_at_ms=excluded.received_at_ms,status=excluded.status, "
            "cards_json=excluded.cards_json,payload_json=excluded.payload_json",
            (run_id, generated_at_ms, int(time.time() * 1000), status,
             json.dumps(clean, ensure_ascii=False), encoded),
        )
        conn.execute("""
            DELETE FROM workspace_agent_snapshots
            WHERE id NOT IN (SELECT id FROM workspace_agent_snapshots ORDER BY id DESC LIMIT 200)
        """)
    return {"stored": len(clean), "run_id": run_id, "execution_enabled": False}


def get_workspace_agent_snapshot(symbol: str | None = None) -> dict[str, Any]:
    with _connection() as conn:
        row = conn.execute(
            "SELECT run_id,generated_at_ms,received_at_ms,status,payload_json "
            "FROM workspace_agent_snapshots ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if row is None:
        return {
            "contract_version": "elia-workspace-cards.v1",
            "state": "WAIT",
            "run_id": None,
            "generated_at_ms": None,
            "received_at_ms": None,
            "cards": [],
            "execution_enabled": False,
        }
    try:
        payload = json.loads(row["payload_json"])
    except (TypeError, ValueError):
        payload = {}
    cards = payload.get("cards") if isinstance(payload.get("cards"), list) else []
    if symbol:
        wanted = symbol.upper()
        if wanted not in ALLOWED_SYMBOLS:
            raise ValueError("Unsupported symbol.")
        cards = [card for card in cards if card.get("symbol") == wanted]
    generated = int(row["generated_at_ms"] or 0)
    age_ms = max(0, int(time.time() * 1000) - generated) if generated else None
    state = "AVAILABLE" if cards else "WAIT"
    if age_ms is not None and age_ms > 180_000:
        state = "STALE"
    return {
        "contract_version": "elia-workspace-cards.v1",
        "state": state,
        "run_id": int(row["run_id"]),
        "generated_at_ms": generated,
        "received_at_ms": int(row["received_at_ms"]),
        "age_ms": age_ms,
        "status": str(row["status"]),
        "cards": cards,
        "signal_reviews": payload.get("signal_reviews") if isinstance(payload.get("signal_reviews"), list) else [],
        "execution_enabled": False,
    }

def get_workspace_agent_history(limit: int = 100, symbol: str | None = None) -> dict[str, Any]:
    """Return deduplicated research candidates with their latest closed-bar outcome review."""
    try:
        limit = max(1, min(int(limit), 200))
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Invalid history limit.")
    wanted = symbol.upper() if symbol else None
    if wanted and wanted not in ALLOWED_SYMBOLS:
        raise ValueError("Unsupported symbol.")
    with _connection() as conn:
        rows = conn.execute(
            "SELECT run_id,generated_at_ms,payload_json FROM workspace_agent_snapshots "
            "ORDER BY id DESC LIMIT 200"
        ).fetchall()
    latest_reviews: dict[str, dict[str, Any]] = {}
    candidates: dict[str, dict[str, Any]] = {}
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except (TypeError, ValueError):
            continue
        reviews = payload.get("signal_reviews", [])
        for review in reviews if isinstance(reviews, list) else []:
            if isinstance(review, dict) and review.get("signal_id"):
                latest_reviews.setdefault(str(review["signal_id"]), review)
        for card in payload.get("cards", []) if isinstance(payload.get("cards"), list) else []:
            if not isinstance(card, dict):
                continue
            card_symbol = str(card.get("symbol") or "").upper()
            if wanted and card_symbol != wanted:
                continue
            facts = card.get("facts") if isinstance(card.get("facts"), dict) else {}
            candidate = facts.get("candidate") if isinstance(facts.get("candidate"), dict) else None
            if not candidate or not candidate.get("candidate_id"):
                continue
            signal_id = str(candidate["candidate_id"])
            if signal_id in candidates:
                continue
            created = candidate.get("signal_created_ms") or candidate.get("source_candle_ts") or row["generated_at_ms"]
            try:
                created = int(created)
                if created < 10**12:
                    created *= 1000
            except (TypeError, ValueError, OverflowError):
                created = int(row["generated_at_ms"])
            candidates[signal_id] = {
                "signal_id": signal_id, "run_id": int(row["run_id"]),
                "created_at_ms": created, "generated_at_ms": int(row["generated_at_ms"]),
                "symbol": card_symbol, "card_type": str(card.get("card_type") or ""),
                "direction": str(candidate.get("direction") or ""),
                "entry": candidate.get("entry"), "stop_loss": candidate.get("stop_loss"),
                "take_profits": candidate.get("take_profits") or [],
                "tier": candidate.get("tier") or "FORMING",
                "tier_index": candidate.get("tier_index") or 3,
                "score": candidate.get("score"),
                "review": latest_reviews.get(signal_id) or candidate.get("review") or {
                    "status": "WAITING_FOR_CLOSED_BAR", "method": "CLOSED_OHLC_PROXY",
                    "execution_result_confirmed": False,
                },
                "evidence_state": "RESEARCH_ONLY", "execution_enabled": False,
            }
    items = sorted(candidates.values(), key=lambda item: item["created_at_ms"], reverse=True)[:limit]
    return {
        "contract_version": "elia-workspace-history.v1",
        "state": "AVAILABLE" if items else "WAIT", "count": len(items),
        "items": items, "execution_enabled": False,
    }
