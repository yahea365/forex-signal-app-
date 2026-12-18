"""Isolated persistence for ELIA Workspace Agent research cards.

This table is deliberately separate from the core signal lifecycle and cannot
create, update, or execute ELIA QUANT trading signals.
"""
from __future__ import annotations

import json
import hashlib
import os
import sqlite3
import time
from collections import Counter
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
    conn.execute("""
        CREATE TABLE IF NOT EXISTS workspace_agent_signals (
            signal_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, direction TEXT NOT NULL,
            horizon TEXT NOT NULL, status TEXT NOT NULL, first_seen_ms INTEGER NOT NULL,
            last_seen_ms INTEGER NOT NULL, payload_json TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_workspace_agent_signals_recent ON workspace_agent_signals(last_seen_ms DESC)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS workspace_agent_protection_events (
            event_id TEXT PRIMARY KEY, signal_id TEXT NOT NULL, symbol TEXT NOT NULL,
            severity TEXT NOT NULL, action TEXT NOT NULL, first_seen_ms INTEGER NOT NULL,
            last_seen_ms INTEGER NOT NULL, payload_json TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_workspace_agent_protection_recent ON workspace_agent_protection_events(last_seen_ms DESC)")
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
    protection_alerts = payload.get("protection_alerts", [])
    active_signals = payload.get("active_signals", [])
    signal_reviews = payload.get("signal_reviews", [])
    if not isinstance(signal_reviews, list) or len(signal_reviews) > 100:
        raise ValueError("Workspace Agent signal reviews must be a bounded list.")
    if not isinstance(protection_alerts, list) or len(protection_alerts) > 36:
        raise ValueError("Workspace Agent protection alerts must be a bounded list.")
    if not isinstance(active_signals, list) or len(active_signals) > 36:
        raise ValueError("Workspace Agent active signals must be a bounded list.")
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
    per_symbol = Counter(card["symbol"] for card in clean)
    if (len(clean) != len(cards) or len(clean) not in {4, 8, 12, 16, 20, 24}
            or any(count != 4 for count in per_symbol.values())):
        # Every included symbol must carry all four card slots. Partial symbol
        # coverage is allowed, but partial slots are not.
        raise ValueError("Workspace Agent card identity, uniqueness, or four-slot completeness check failed.")
    run_id = int(payload.get("run_id") or 0)
    if run_id <= 0:
        raise ValueError("Workspace Agent run_id must be a positive integer.")
    now_ms = int(time.time() * 1000)
    generated_at_ms = int(payload.get("generated_at_ms") or now_ms)
    if generated_at_ms <= 0 or generated_at_ms > now_ms + 60_000:
        raise ValueError("Workspace Agent generated_at_ms must be positive and not in the future.")
    status = str(payload.get("status") or "PARTIAL")[:32]
    normalized = {
        "contract_version": "elia-workspace-cards.v1",
        "run_id": run_id,
        "generated_at_ms": generated_at_ms,
        "status": status,
        "cards": clean,
        "protection_alerts": protection_alerts,
        "active_signals": active_signals,
        "signal_reviews": signal_reviews,
        "signal_feed_available": payload.get("signal_feed_available") is True,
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
        if normalized["signal_feed_available"]:
            conn.execute(
                "UPDATE workspace_agent_signals SET status='NO_LONGER_ACTIVE' "
                "WHERE status IN ('ACTIVE','WATCHLIST','RESEARCH_ONLY','OBSERVE_ONLY','READY_FOR_TEAM_REVIEW')"
            )
            seen = set()
            for item in active_signals:
                if not isinstance(item, dict):
                    continue
                signal_id = str(item.get("signal_id") or "").strip()
                symbol = str(item.get("symbol") or "").upper()
                direction = str(item.get("direction") or "").upper()
                horizon = str(item.get("horizon") or item.get("cycle") or "").upper()
                meta_state = str(item.get("meta_state") or "ACTIVE").upper()
                tier_map = {
                    "ACTIVE": ("STRONG", 1),
                    "READY_FOR_TEAM_REVIEW": ("VALID", 2),
                    "WATCHLIST": ("VALID", 2),
                    "RESEARCH_ONLY": ("FORMING", 3),
                    "OBSERVE_ONLY": ("FORMING", 3),
                }
                if (not signal_id or symbol not in ALLOWED_SYMBOLS or direction not in {"BUY","SELL"}
                        or horizon not in {"SCALP","SWING","MULTI_DAY","REVERSAL"}
                        or meta_state not in tier_map):
                    continue
                try:
                    entry = float(item["entry"]); stop = float(item["stop_loss"])
                    targets = [float(x) for x in item.get("take_profits", [])]
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
                if not (entry > 0 and stop > 0 and 1 <= len(targets) <= 3
                        and all(x > 0 for x in targets)
                        and ((direction == "BUY" and stop < entry and all(x > entry for x in targets))
                             or (direction == "SELL" and stop > entry and all(x < entry for x in targets)))):
                    continue
                seen.add(signal_id)
                tier, tier_index = tier_map[meta_state]
                item = {**item, "meta_state": meta_state, "tier": item.get("tier") or tier,
                        "tier_index": int(item.get("tier_index") or tier_index),
                        "execution_enabled": False}
                encoded_signal = json.dumps(item, ensure_ascii=False, separators=(",",":"))
                conn.execute("""
                    INSERT INTO workspace_agent_signals(signal_id,symbol,direction,horizon,status,first_seen_ms,last_seen_ms,payload_json)
                    VALUES(?,?,?,?,?,?,?,?)
                    ON CONFLICT(signal_id) DO UPDATE SET
                    symbol=excluded.symbol,direction=excluded.direction,horizon=excluded.horizon,
                    status=excluded.status,last_seen_ms=excluded.last_seen_ms,payload_json=excluded.payload_json
                """,(signal_id,symbol,direction,horizon,meta_state,generated_at_ms,generated_at_ms,encoded_signal))
        # Persist every Workspace research card, including observation-only turning-point
        # cards without an executable entry. Stable identities prevent each 25s snapshot
        # from creating duplicate history rows.
        for card in clean:
            facts = card.get("facts") if isinstance(card.get("facts"), dict) else {}
            candidate = facts.get("candidate") if isinstance(facts.get("candidate"), dict) else {}
            symbol = str(card.get("symbol") or "").upper()
            card_type = str(card.get("card_type") or "").upper()
            horizon = "REVERSAL" if card_type == "FUTURE_TURNING_POINT" else card_type
            direction = str(candidate.get("direction") or facts.get("direction") or "").upper()
            if direction not in {"BUY", "SELL"}:
                direction = "UNKNOWN"
            candidate_id = str(candidate.get("candidate_id") or candidate.get("signal_id") or candidate.get("id") or "").strip()
            if candidate_id:
                signal_id = candidate_id
            else:
                identity = "|".join(str(x or "") for x in (
                    symbol, card_type, facts.get("timeframe"), facts.get("source_candle_ts"),
                    facts.get("last_close"), facts.get("trend"), facts.get("recent_support_zone_low"),
                    facts.get("recent_resistance_zone_high"),
                ))
                signal_id = "workspace-observation:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
            if not signal_id or symbol not in ALLOWED_SYMBOLS or horizon not in {"SCALP", "SWING", "MULTI_DAY", "REVERSAL"}:
                continue
            stored_card = {
                **card, "signal_id": signal_id, "symbol": symbol, "direction": direction,
                "horizon": horizon, "card_type": card_type,
                "engine_id": str(candidate.get("engine_id") or candidate.get("engine") or card_type),
                "signal_created_ms": candidate.get("signal_created_ms") or candidate.get("generated_at_ms") or generated_at_ms,
                "entry": candidate.get("entry"), "stop_loss": candidate.get("stop_loss"),
                "take_profits": candidate.get("take_profits") if isinstance(candidate.get("take_profits"), list) else [],
                "meta_state": "RESEARCH_ONLY", "evidence_state": "RESEARCH_ONLY",
                "decision": "OBSERVE_ONLY",
                "review": {"status": "OBSERVATION_ONLY", "terminal": True,
                           "note": "این کارت مشاهده پژوهشی است؛ سطوح ورود/حدضرر/اهداف معتبر برای ارزیابی TP/SL ندارد."}
                    if not candidate else {},
                "execution_enabled": False,
            }
            try:
                created_ms = int(stored_card["signal_created_ms"] or generated_at_ms)
            except (TypeError, ValueError, OverflowError):
                created_ms = generated_at_ms
            if created_ms < 10**12:
                created_ms *= 1000
            existing_card_row = conn.execute(
                "SELECT payload_json FROM workspace_agent_signals WHERE signal_id=?", (signal_id,)
            ).fetchone()
            if existing_card_row and candidate:
                try:
                    previous_card = json.loads(existing_card_row["payload_json"])
                    previous_review = previous_card.get("review") if isinstance(previous_card, dict) else None
                    if isinstance(previous_review, dict) and previous_review:
                        stored_card["review"] = previous_review
                except (TypeError, ValueError):
                    pass
            encoded_card = json.dumps(stored_card, ensure_ascii=False, separators=(",", ":"))
            conn.execute("""
                INSERT INTO workspace_agent_signals(signal_id,symbol,direction,horizon,status,first_seen_ms,last_seen_ms,payload_json)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(signal_id) DO UPDATE SET
                  symbol=excluded.symbol,direction=excluded.direction,horizon=excluded.horizon,
                  status='RESEARCH_ONLY',last_seen_ms=excluded.last_seen_ms,payload_json=excluded.payload_json
            """, (signal_id, symbol, direction, horizon, "RESEARCH_ONLY", created_ms, generated_at_ms, encoded_card))

        # Persist Workspace Agent research candidates as reviewable signal history.
        # They remain non-executable and are separate from ELIA QUANT core signals.
        for candidate in protection_alerts:
            if not isinstance(candidate, dict) or str(candidate.get("alert_type") or "").upper() not in {
                "DEMO_SIGNAL_CANDIDATE", "TYPE4_RESEARCH_CANDIDATE"
            }:
                continue
            signal_id = str(candidate.get("signal_id") or "").strip()
            symbol = str(candidate.get("symbol") or "").upper()
            direction = str(candidate.get("direction") or "").upper()
            horizon = str(candidate.get("horizon") or "").upper()
            if horizon == "FUTURE_TURNING_POINT":
                horizon = "REVERSAL"
            if (not signal_id or symbol not in ALLOWED_SYMBOLS or direction not in {"BUY", "SELL"}
                    or horizon not in {"SCALP", "SWING", "MULTI_DAY", "REVERSAL"}):
                continue
            try:
                entry = float(candidate["entry"])
                stop = float(candidate["stop_loss"])
                targets = [float(x) for x in candidate.get("take_profits", [])]
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if not (entry > 0 and stop > 0 and 1 <= len(targets) <= 3
                    and all(x > 0 for x in targets)
                    and ((direction == "BUY" and stop < entry and all(x > entry for x in targets))
                         or (direction == "SELL" and stop > entry and all(x < entry for x in targets)))):
                continue
            try:
                signal_created_ms = int(candidate.get("signal_created_ms") or candidate.get("generated_at_ms") or generated_at_ms)
            except (TypeError, ValueError, OverflowError):
                signal_created_ms = generated_at_ms
            if signal_created_ms < 10**12:
                signal_created_ms *= 1000
            tier = str(candidate.get("tier") or "FORMING").upper()
            tier_index = int(candidate.get("tier_index") or {"STRONG": 1, "VALID": 2, "FORMING": 3}.get(tier, 3))
            stored_candidate = {
                **candidate, "horizon": horizon, "meta_state": "RESEARCH_ONLY",
                "tier": tier, "tier_index": tier_index,
                "signal_created_ms": signal_created_ms, "execution_enabled": False,
            }
            encoded_candidate = json.dumps(stored_candidate, ensure_ascii=False, separators=(",", ":"))
            conn.execute("""
                INSERT INTO workspace_agent_signals(signal_id,symbol,direction,horizon,status,first_seen_ms,last_seen_ms,payload_json)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(signal_id) DO UPDATE SET
                symbol=excluded.symbol,direction=excluded.direction,horizon=excluded.horizon,
                status='RESEARCH_ONLY',last_seen_ms=excluded.last_seen_ms,payload_json=excluded.payload_json
            """, (signal_id, symbol, direction, horizon, "RESEARCH_ONLY",
                  signal_created_ms, generated_at_ms, encoded_candidate))
        for review in signal_reviews:
            if not isinstance(review, dict):
                continue
            signal_id = str(review.get("signal_id") or "").strip()
            if not signal_id:
                continue
            row = conn.execute("SELECT payload_json FROM workspace_agent_signals WHERE signal_id=?", (signal_id,)).fetchone()
            if row is None:
                continue
            try:
                stored = json.loads(row["payload_json"])
                if not isinstance(stored, dict):
                    stored = {}
            except (TypeError, ValueError):
                stored = {}
            stored["review"] = review
            conn.execute("UPDATE workspace_agent_signals SET payload_json=? WHERE signal_id=?",
                (json.dumps(stored,ensure_ascii=False,separators=(",",":")),signal_id))
        for alert in protection_alerts:
            if not isinstance(alert, dict):
                continue
            # Research candidates are stored in the signal history above, not duplicated as protection alerts.
            if str(alert.get("alert_type") or "").upper() in {"DEMO_SIGNAL_CANDIDATE", "TYPE4_RESEARCH_CANDIDATE"}:
                continue
            alert_type = str(alert.get("alert_type") or "").upper()
            if alert_type in {"DEMO_SIGNAL_CANDIDATE", "TYPE4_RESEARCH_CANDIDATE"}:
                continue
            event_id = str(alert.get("event_id") or "").strip()
            signal_id = str(alert.get("signal_id") or "").strip()
            symbol = str(alert.get("symbol") or "").upper()
            severity = str(alert.get("severity") or "").upper()
            action = str(alert.get("action") or "").upper()
            if (not event_id or not signal_id or symbol not in ALLOWED_SYMBOLS
                    or severity not in {"WARNING","HIGH","RESEARCH","FORMING","VALID","STRONG"}
                    or action not in {"PROTECT_PARTIAL_PROFIT","REVIEW_FULL_EXIT","REVERSAL_RISK_WARNING","TYPE4_RESEARCH_CANDIDATE","DEMO_SIGNAL_CANDIDATE"}):
                continue
            encoded_alert = json.dumps(alert, ensure_ascii=False, separators=(",",":"))
            conn.execute("""
                INSERT INTO workspace_agent_protection_events(event_id,signal_id,symbol,severity,action,first_seen_ms,last_seen_ms,payload_json)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(event_id) DO UPDATE SET last_seen_ms=excluded.last_seen_ms,payload_json=excluded.payload_json
            """,(event_id,signal_id,symbol,severity,action,generated_at_ms,generated_at_ms,encoded_alert))
        conn.execute("""
            DELETE FROM workspace_agent_signals
            WHERE signal_id NOT IN (SELECT signal_id FROM workspace_agent_signals ORDER BY last_seen_ms DESC LIMIT 500)
        """)
        conn.execute("""
            DELETE FROM workspace_agent_protection_events
            WHERE event_id NOT IN (SELECT event_id FROM workspace_agent_protection_events ORDER BY last_seen_ms DESC LIMIT 500)
        """)
    return {"stored": len(clean), "stored_signals": len(active_signals), "stored_protection_alerts": len(protection_alerts), "run_id": run_id, "execution_enabled": False}


def get_workspace_agent_snapshot(symbol: str | None = None) -> dict[str, Any]:
    with _connection() as conn:
        row = conn.execute(
            "SELECT run_id,generated_at_ms,received_at_ms,status,payload_json "
            "FROM workspace_agent_snapshots ORDER BY generated_at_ms DESC,id DESC LIMIT 1"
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
        "active_signals": payload.get("active_signals") if isinstance(payload.get("active_signals"), list) else [],
        "signal_feed_available": payload.get("signal_feed_available") is True,
        "signal_reviews": payload.get("signal_reviews") if isinstance(payload.get("signal_reviews"), list) else [],
        "execution_enabled": False,
    }


def get_workspace_agent_history(limit: int = 100) -> dict[str, Any]:
    """Return isolated Workspace Agent signal history and reversal/profit-protection events."""
    bounded = max(1, min(200, int(limit)))
    with _connection() as conn:
        signal_rows = conn.execute(
            "SELECT signal_id,symbol,direction,horizon,status,first_seen_ms,last_seen_ms,payload_json "
            "FROM workspace_agent_signals ORDER BY last_seen_ms DESC LIMIT ?", (bounded,)
        ).fetchall()
        alert_rows = conn.execute(
            "SELECT event_id,signal_id,symbol,severity,action,first_seen_ms,last_seen_ms,payload_json "
            "FROM workspace_agent_protection_events WHERE action NOT IN ('DEMO_SIGNAL_CANDIDATE','TYPE4_RESEARCH_CANDIDATE') "
            "ORDER BY last_seen_ms DESC LIMIT ?", (bounded,)
        ).fetchall()
    def unpack(rows, fields):
        result=[]
        for row in rows:
            item={name:row[name] for name in fields}
            try:item["data"]=json.loads(row["payload_json"])
            except (TypeError,ValueError):item["data"]={}
            result.append(item)
        return result
    return {
        "signals": unpack(signal_rows, ("signal_id","symbol","direction","horizon","status","first_seen_ms","last_seen_ms")),
        "protection_alerts": unpack(alert_rows, ("event_id","signal_id","symbol","severity","action","first_seen_ms","last_seen_ms")),
        "execution_enabled": False,
    }
