"""Workspace-only durable signal history and TP/SL outcome ledger.

Only candidate cards produced by this Workspace Agent are admitted. ELIA QUANT
bridge signals and protection events are deliberately excluded from this journal.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

WORKSPACE_PROJECT_ID = os.environ.get("ELIA_WORKSPACE_PROJECT_ID", "ELIA_WORKSPACE_AGENT").strip() or "ELIA_WORKSPACE_AGENT"
ARCHIVE_AFTER_MS = 300_000
_ALLOWED_SYMBOLS = {"EURUSD", "GBPUSD", "USDJPY"}


def _connect():
    path = os.environ.get("FX_APP_DB_PATH", "/data/fx_app_history.sqlite3")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS workspace_agent_signal_history(
      signal_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, direction TEXT NOT NULL,
      generated_at_ms INTEGER NOT NULL, payload_json TEXT NOT NULL,
      review_json TEXT NOT NULL, updated_at_ms INTEGER NOT NULL,
      workspace_project_id TEXT NOT NULL DEFAULT 'ELIA_WORKSPACE_AGENT',
      source TEXT NOT NULL DEFAULT 'UNKNOWN', archived_at_ms INTEGER,
      performance_eligible INTEGER NOT NULL DEFAULT 0, engine_id TEXT NOT NULL DEFAULT ''
    )""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(workspace_agent_signal_history)")}
    migrations = {
        "workspace_project_id": "TEXT NOT NULL DEFAULT 'ELIA_WORKSPACE_AGENT'",
        "source": "TEXT NOT NULL DEFAULT 'UNKNOWN'",
        "archived_at_ms": "INTEGER",
        "performance_eligible": "INTEGER NOT NULL DEFAULT 0",
        "engine_id": "TEXT NOT NULL DEFAULT ''",
    }
    for name, declaration in migrations.items():
        if name not in columns:
            db.execute(f"ALTER TABLE workspace_agent_signal_history ADD COLUMN {name} {declaration}")
    db.execute("CREATE INDEX IF NOT EXISTS idx_workspace_signal_history_time ON workspace_agent_signal_history(generated_at_ms DESC)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_workspace_signal_history_project ON workspace_agent_signal_history(workspace_project_id,source,generated_at_ms DESC)")
    # Safe legacy recovery: old card records carried card_type + RESEARCH_ONLY;
    # bridge signal records did not. Never infer Workspace provenance from a bare ID.
    rows = db.execute("SELECT signal_id,payload_json,source FROM workspace_agent_signal_history WHERE source='UNKNOWN'").fetchall()
    for row in rows:
        try:
            item = json.loads(row["payload_json"])
        except (TypeError, ValueError):
            item = {}
        is_workspace_card = bool(
            isinstance(item, dict) and item.get("card_type")
            and item.get("evidence_state") == "RESEARCH_ONLY"
        )
        source = "WORKSPACE_AGENT" if is_workspace_card else "ELIA_QUANT_BRIDGE"
        eligible = bool(
            is_workspace_card and item.get("performance_eligible") is True
            and str(item.get("validation_state") or "").upper() in {"APPROVED", "VALIDATED"}
            and item.get("is_test") is not True and item.get("is_research") is not True
        )
        db.execute(
            "UPDATE workspace_agent_signal_history SET source=?,workspace_project_id=?,performance_eligible=?,engine_id=? WHERE signal_id=?",
            (source, WORKSPACE_PROJECT_ID if is_workspace_card else "ELIA_QUANT",
             int(eligible), str(item.get("engine_id") or item.get("engine") or item.get("card_type") or ""), row["signal_id"]),
        )
    db.commit()
    return db


def _to_ms(value: Any, fallback: int) -> int:
    try:
        stamp = int(value)
    except (TypeError, ValueError, OverflowError):
        return fallback
    if stamp <= 0:
        return fallback
    return stamp * 1000 if stamp < 10**12 else stamp


def _performance_eligible(candidate: dict, card: dict) -> bool:
    evidence = str(card.get("evidence_state") or candidate.get("evidence_state") or "").upper()
    decision = str(card.get("decision") or candidate.get("decision") or "").upper()
    validation = str(candidate.get("validation_state") or "").upper()
    return bool(
        candidate.get("performance_eligible") is True
        and validation in {"APPROVED", "VALIDATED"}
        and evidence not in {"RESEARCH_ONLY", "THEORETICAL", "UNVALIDATED"}
        and decision not in {"OBSERVE_ONLY", "RESEARCH_ONLY", "BLOCKED", "REJECTED"}
        and candidate.get("is_test") is not True
        and candidate.get("is_research") is not True
    )



def _merge_review(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Merge quote and candle reviews without allowing a weaker proxy to erase touches."""
    old_method = str(existing.get("method") or "").upper()
    new_method = str(incoming.get("method") or "").upper()
    if old_method == "LIVE_BID_ASK_QUOTE" and new_method != "LIVE_BID_ASK_QUOTE":
        # The candle proxy may add information for diagnostics, never new live touches.
        return existing
    if old_method != "LIVE_BID_ASK_QUOTE" and new_method != "LIVE_BID_ASK_QUOTE":
        return incoming
    if new_method == "LIVE_BID_ASK_QUOTE" and old_method != "LIVE_BID_ASK_QUOTE":
        # Keep the prior candle-only result for audit, but do not count it as a
        # live quote touch. The first valid live quote starts a separate ledger.
        existing = {"ohlc_proxy_review": existing} if existing else {}

    def highest(item: dict[str, Any]) -> int:
        values = []
        try:
            values.append(int(item.get("highest_target_reached") or 0))
        except (TypeError, ValueError, OverflowError):
            pass
        status = str(item.get("status") or "").upper()
        for candidate in (status,):
            if candidate.startswith("TP") and candidate[2:3] in {"1", "2", "3"}:
                values.append(int(candidate[2]))
            if candidate.startswith("STOP_AFTER_TP") and candidate[len("STOP_AFTER_TP"):len("STOP_AFTER_TP")+1] in {"1", "2", "3"}:
                values.append(int(candidate[len("STOP_AFTER_TP")]))
        touched = item.get("targets_touched")
        if isinstance(touched, list):
            for value in touched:
                try:
                    number = int(value)
                    if 1 <= number <= 3:
                        values.append(number)
                except (TypeError, ValueError, OverflowError):
                    continue
        return max(0, min(3, max(values or [0])))

    old_high = highest(existing)
    new_high = highest(incoming)
    high = max(old_high, new_high)
    stop_hit = (
        existing.get("stop_loss_touched") is True
        or incoming.get("stop_loss_touched") is True
        or str(existing.get("status") or "").upper() == "STOP_LOSS"
        or str(incoming.get("status") or "").upper() == "STOP_LOSS"
        or str(existing.get("status") or "").upper().startswith("STOP_AFTER_TP")
        or str(incoming.get("status") or "").upper().startswith("STOP_AFTER_TP")
    )
    old_status = str(existing.get("status") or "").upper()
    new_status = str(incoming.get("status") or "").upper()
    expired = old_status == "EXPIRED" or new_status == "EXPIRED"
    if expired:
        status = "EXPIRED"
    elif stop_hit:
        status = "STOP_AFTER_TP" + str(high) if high else "STOP_LOSS"
    elif high >= 3:
        status = "TP3_REACHED"
    elif high:
        status = "TP" + str(high) + "_REACHED"
    else:
        status = new_status or old_status or "OPEN"

    touched = set(range(1, high + 1))
    for item in (existing, incoming):
        values = item.get("targets_touched")
        if isinstance(values, list):
            for value in values:
                try:
                    number = int(value)
                    if 1 <= number <= 3:
                        touched.add(number)
                except (TypeError, ValueError, OverflowError):
                    continue

    sequence = []
    seen = set()
    for item in (existing, incoming):
        events = item.get("event_sequence")
        if not isinstance(events, list):
            continue
        for event in events:
            if not isinstance(event, dict):
                continue
            key = (str(event.get("event") or event.get("type") or ""),
                   str(event.get("target") or ""), str(event.get("timestamp_ms") or event.get("ts_ms") or ""))
            if key not in seen:
                seen.add(key)
                sequence.append(event)

    live = incoming if new_method == "LIVE_BID_ASK_QUOTE" else existing
    merged = {**existing, **incoming, **live}
    merged.update({
        "status": status,
        "highest_target_reached": high,
        "targets_touched": sorted(touched),
        "stop_loss_touched": stop_hit,
        "terminal": bool(expired or stop_hit or high >= 3),
        "method": "LIVE_BID_ASK_QUOTE",
        "event_sequence": sequence[-24:],
        "execution_result_confirmed": False,
    })
    return merged


def record_workspace_agent_signals(payload: dict[str, Any]) -> dict[str, int]:
    """Upsert only Workspace-authored card candidates; core feed is never admitted."""
    if not isinstance(payload, dict):
        raise ValueError("Invalid history payload")
    now = int(time.time() * 1000)
    generated = _to_ms(payload.get("generated_at_ms"), now)
    cards = payload.get("cards", [])
    if not isinstance(cards, list):
        cards = []
    candidates: dict[str, dict] = {}
    for card in cards:
        if not isinstance(card, dict):
            continue
        symbol = str(card.get("symbol") or "").upper()
        facts = card.get("facts") if isinstance(card.get("facts"), dict) else {}
        candidate = facts.get("candidate") if isinstance(facts.get("candidate"), dict) else None
        if not candidate:
            continue
        sid = str(candidate.get("candidate_id") or "").strip()
        direction = str(candidate.get("direction") or "").upper()
        if not sid or symbol not in _ALLOWED_SYMBOLS or direction not in {"BUY", "SELL"}:
            continue
        item = {
            **candidate,
            "signal_id": sid,
            "candidate_id": sid,
            "symbol": symbol,
            "direction": direction,
            "horizon": candidate.get("horizon") or card.get("card_type"),
            "card_type": str(card.get("card_type") or candidate.get("horizon") or "").upper(),
            "engine_id": str(candidate.get("engine_id") or candidate.get("engine") or card.get("card_type") or ""),
            "generated_at_ms": _to_ms(candidate.get("generated_at_ms") or candidate.get("signal_created_ms") or candidate.get("created_ms") or card.get("generated_at_ms"), generated),
            "workspace_project_id": WORKSPACE_PROJECT_ID,
            "source": "WORKSPACE_AGENT",
            "evidence_state": str(card.get("evidence_state") or "RESEARCH_ONLY"),
            "decision": str(card.get("decision") or "OBSERVE_ONLY"),
            "performance_eligible": _performance_eligible(candidate, card),
            "execution_enabled": False,
        }
        candidates[sid] = item

    # Workspace-authored candidate alerts are valid signal-history entries too.
    # Do not ingest ordinary protection alerts or ELIA QUANT bridge signals.
    alerts = payload.get("protection_alerts", [])
    if isinstance(alerts, list):
        for alert in alerts:
            if not isinstance(alert, dict) or str(alert.get("alert_type") or "").upper() not in {
                "DEMO_SIGNAL_CANDIDATE", "TYPE4_RESEARCH_CANDIDATE"
            }:
                continue
            sid = str(alert.get("signal_id") or alert.get("candidate_id") or "").strip()
            symbol = str(alert.get("symbol") or "").upper()
            direction = str(alert.get("direction") or "").upper()
            horizon = str(alert.get("horizon") or alert.get("card_type") or "").upper()
            if horizon == "FUTURE_TURNING_POINT":
                horizon = "REVERSAL"
            if not sid or symbol not in _ALLOWED_SYMBOLS or direction not in {"BUY", "SELL"}:
                continue
            item = {
                **alert,
                "signal_id": sid,
                "candidate_id": str(alert.get("candidate_id") or sid),
                "symbol": symbol,
                "direction": direction,
                "horizon": horizon,
                "card_type": horizon,
                "engine_id": str(alert.get("engine_id") or alert.get("engine") or horizon),
                "generated_at_ms": _to_ms(alert.get("signal_created_ms") or alert.get("generated_at_ms"), generated),
                "workspace_project_id": WORKSPACE_PROJECT_ID,
                "source": "WORKSPACE_AGENT",
                "evidence_state": "RESEARCH_ONLY",
                "decision": "OBSERVE_ONLY",
                "performance_eligible": False,
                "execution_enabled": False,
            }
            candidates[sid] = item

    db = _connect()
    count = 0
    try:
        # Keep the original creation timestamp and identity on repeated snapshots.
        for sid, item in candidates.items():
            existing = db.execute(
                "SELECT generated_at_ms,payload_json,review_json,source,workspace_project_id "
                "FROM workspace_agent_signal_history WHERE signal_id=?",
                (sid,),
            ).fetchone()
            # A global-ID collision must never overwrite a core/other-project row.
            if existing and (existing["source"] != "WORKSPACE_AGENT"
                             or existing["workspace_project_id"] != WORKSPACE_PROJECT_ID):
                continue
            old = existing
            old_payload, old_review = {}, {}
            if old:
                try: old_payload = json.loads(old["payload_json"])
                except (TypeError, ValueError): old_payload = {}
                try: old_review = json.loads(old["review_json"])
                except (TypeError, ValueError): old_review = {}
            item = {**old_payload, **item}
            stamp = int(old["generated_at_ms"]) if old else _to_ms(item.get("generated_at_ms"), generated)
            review = old_review if isinstance(old_review, dict) else {}
            db.execute("""INSERT INTO workspace_agent_signal_history
                (signal_id,symbol,direction,generated_at_ms,payload_json,review_json,updated_at_ms,
                 workspace_project_id,source,archived_at_ms,performance_eligible,engine_id)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(signal_id) DO UPDATE SET
                 symbol=excluded.symbol,direction=excluded.direction,payload_json=excluded.payload_json,
                 updated_at_ms=excluded.updated_at_ms,workspace_project_id=excluded.workspace_project_id,
                 source=excluded.source,performance_eligible=excluded.performance_eligible,
                 engine_id=excluded.engine_id""",
                (sid, item["symbol"], item["direction"], stamp,
                 json.dumps(item, ensure_ascii=False, separators=(",", ":")),
                 json.dumps(review, ensure_ascii=False, separators=(",", ":")), now,
                 WORKSPACE_PROJECT_ID, "WORKSPACE_AGENT", None,
                 int(bool(item["performance_eligible"])), str(item.get("engine_id") or "")))
            count += 1

        # Reviews are attached only to known Workspace candidate IDs. Reviews for
        # ELIA QUANT bridge IDs or unrelated protection events are ignored.
        reviews = payload.get("signal_reviews", [])
        if isinstance(reviews, list):
            for review in reviews:
                if not isinstance(review, dict):
                    continue
                sid = str(review.get("signal_id") or "").strip()
                if not sid:
                    continue
                row = db.execute(
                    "SELECT review_json FROM workspace_agent_signal_history "
                    "WHERE signal_id=? AND source='WORKSPACE_AGENT' AND workspace_project_id=?",
                    (sid, WORKSPACE_PROJECT_ID),
                ).fetchone()
                if row is None:
                    continue
                try:
                    existing_review = json.loads(row["review_json"] or "{}")
                except (TypeError, ValueError):
                    existing_review = {}
                if not isinstance(existing_review, dict):
                    existing_review = {}
                merged_review = _merge_review(existing_review, review)
                db.execute(
                    "UPDATE workspace_agent_signal_history SET review_json=?,updated_at_ms=? WHERE signal_id=? AND source='WORKSPACE_AGENT' AND workspace_project_id=?",
                    (json.dumps(merged_review, ensure_ascii=False, separators=(",", ":")), now, sid, WORKSPACE_PROJECT_ID),
                )

        # Archive is a presentation transition only; it never stops outcome review.
        db.execute(
            "UPDATE workspace_agent_signal_history SET archived_at_ms=generated_at_ms+? "
            "WHERE source='WORKSPACE_AGENT' AND workspace_project_id=? AND archived_at_ms IS NULL AND generated_at_ms<=?",
            (ARCHIVE_AFTER_MS, WORKSPACE_PROJECT_ID, now - ARCHIVE_AFTER_MS),
        )
        db.commit()
    finally:
        db.close()
    return {"upserted": count, "workspace_project_id": WORKSPACE_PROJECT_ID,
            "excluded_core_signals": len(payload.get("active_signals", [])) if isinstance(payload.get("active_signals"), list) else 0,
            "execution_enabled": False}



def _quote_timestamp_ms(quote: dict[str, Any], now_ms: int) -> tuple[int | None, int | None]:
    """Return provider quote timestamp and age; never treat an undated quote as fresh."""
    from datetime import datetime
    for key in ("timestamp_ms", "ts_ms", "time_ms", "updated_at_ms", "timestamp", "ts", "time"):
        value = quote.get(key)
        if value in (None, ""):
            continue
        try:
            if isinstance(value, str) and ("T" in value or "-" in value):
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                stamp = int(parsed.timestamp() * 1000)
            else:
                stamp = int(float(value))
                if stamp < 10**12:
                    stamp *= 1000
            if stamp > 0:
                return stamp, max(0, now_ms - stamp)
        except (TypeError, ValueError, OverflowError):
            continue
    try:
        age = float(quote.get("data_age_seconds"))
        if age >= 0 and age < float("inf"):
            age_ms = int(age * 1000)
            return now_ms - age_ms, age_ms
    except (TypeError, ValueError, OverflowError):
        pass
    return None, None


def review_workspace_signals_live(
    quotes: dict[str, Any], now_ms: int | None = None, max_age_ms: int | None = None,
) -> dict[str, int]:
    """Update Workspace-only TP/SL touches from fresh executable-side Bid/Ask quotes.

    BUY exits are evaluated on Bid; SELL exits are evaluated on Ask. Missing,
    malformed, or stale quotes are ignored and never converted into a no-touch.
    This is a quote-touch audit, not proof of broker fills or monetary P/L.
    """
    now = int(now_ms or time.time() * 1000)
    if max_age_ms is None:
        try:
            max_age_ms = max(5_000, min(180_000, int(os.environ.get("ELIA_SIGNAL_REVIEW_MAX_QUOTE_AGE_MS", "90000"))))
        except (TypeError, ValueError, OverflowError):
            max_age_ms = 90_000
    if not isinstance(quotes, dict):
        return {"reviewed": 0, "stale_or_invalid": 0, "execution_enabled": False}

    db = _connect()
    reviewed = stale = 0
    try:
        rows = db.execute(
            "SELECT signal_id,symbol,direction,generated_at_ms,payload_json,review_json "
            "FROM workspace_agent_signal_history WHERE source='WORKSPACE_AGENT' "
            "AND workspace_project_id=?",
            (WORKSPACE_PROJECT_ID,),
        ).fetchall()
        for row in rows:
            symbol = str(row["symbol"] or "").upper()
            quote = quotes.get(symbol)
            if not isinstance(quote, dict):
                continue
            try:
                bid, ask = float(quote.get("bid")), float(quote.get("ask"))
            except (TypeError, ValueError, OverflowError):
                stale += 1
                continue
            if not (0 < bid <= ask and bid < float("inf") and ask < float("inf")):
                stale += 1
                continue
            quote_ts, quote_age = _quote_timestamp_ms(quote, now)
            if quote_ts is None or quote_age is None or quote_age > max_age_ms or quote_ts > now + 5_000:
                stale += 1
                continue

            try:
                payload = json.loads(row["payload_json"] or "{}")
                review = json.loads(row["review_json"] or "{}")
            except (TypeError, ValueError):
                stale += 1
                continue
            if not isinstance(payload, dict) or not isinstance(review, dict):
                stale += 1
                continue
            if str(review.get("method") or "").upper() != "LIVE_BID_ASK_QUOTE":
                # Never bootstrap a live outcome from a candle-range proxy.
                review = {"ohlc_proxy_review": review} if review else {}
            previous_status = str(review.get("status") or "").upper()
            # TP1/TP2 are milestones, not terminal states: keep following the
            # signal until TP3, SL, or its explicit expiry is reached.
            if (review.get("terminal") is True and
                    (previous_status == "TP3_REACHED" or previous_status == "STOP_LOSS"
                     or previous_status.startswith("STOP_AFTER_TP") or previous_status == "EXPIRED")):
                continue
            if quote_ts < int(row["generated_at_ms"] or 0):
                stale += 1
                continue
            try:
                expires_minutes = float(payload.get("expires_minutes") or 0)
            except (TypeError, ValueError, OverflowError):
                expires_minutes = 0
            expiry_ms = (int(row["generated_at_ms"]) + int(expires_minutes * 60_000)
                         if expires_minutes > 0 else None)
            if expiry_ms is not None and quote_ts > expiry_ms:
                try:
                    expiry_highest = max(0, min(3, int(review.get("highest_target_reached") or 0)))
                except (TypeError, ValueError, OverflowError):
                    expiry_highest = 0
                expired_review = {
                    **review, "status": "EXPIRED", "terminal": True,
                    "highest_target_reached": expiry_highest,
                    "stop_loss_touched": review.get("stop_loss_touched") is True,
                    "method": "LIVE_BID_ASK_QUOTE", "quote_timestamp_ms": quote_ts,
                    "quote_age_ms": quote_age, "updated_at_ms": now,
                    "execution_result_confirmed": False,
                    "note": "مهلت سیگنال پیش از این مظنه پایان یافته است؛ لمس‌های قبلی حفظ شده‌اند.",
                }
                db.execute(
                    "UPDATE workspace_agent_signal_history SET review_json=?,updated_at_ms=? "
                    "WHERE signal_id=? AND source='WORKSPACE_AGENT' AND workspace_project_id=?",
                    (json.dumps(expired_review, ensure_ascii=False, separators=(",", ":")),
                     now, row["signal_id"], WORKSPACE_PROJECT_ID),
                )
                reviewed += 1
                continue
            direction = str(row["direction"] or "").upper()
            if direction not in {"BUY", "SELL"}:
                continue
            # A BUY is closed on Bid; a SELL is closed on Ask.
            exit_side = "BID" if direction == "BUY" else "ASK"
            price = bid if direction == "BUY" else ask
            try:
                entry = float(payload.get("entry"))
                stop = float(payload.get("stop_loss"))
                targets = [float(x.get("price") if isinstance(x, dict) else x)
                           for x in (payload.get("take_profits") or [])[:3]]
            except (TypeError, ValueError, OverflowError):
                stale += 1
                continue
            if entry <= 0 or stop <= 0 or not targets:
                stale += 1
                continue
            valid_levels = (
                stop < entry and all(x > entry for x in targets) if direction == "BUY"
                else stop > entry and all(x < entry for x in targets)
            )
            if not valid_levels:
                stale += 1
                continue

            touched = set()
            raw_touched = review.get("targets_touched")
            if isinstance(raw_touched, list):
                touched.update(int(x) for x in raw_touched
                               if str(x).isdigit() and 1 <= int(x) <= 3)
            try:
                previous_highest = max(0, min(3, int(review.get("highest_target_reached") or 0)))
            except (TypeError, ValueError, OverflowError):
                previous_highest = 0
            touched.update(range(1, previous_highest + 1))
            highest = max(touched, default=0)
            events = list(review.get("event_sequence") or []) if isinstance(review.get("event_sequence"), list) else []
            event_keys = set()
            for event in events:
                if not isinstance(event, dict):
                    continue
                try:
                    event_keys.add((str(event.get("event")), int(event.get("target", 0) or 0)))
                except (TypeError, ValueError, OverflowError):
                    continue
            for index, target in enumerate(targets, start=1):
                hit = price >= target if direction == "BUY" else price <= target
                if hit and index not in touched:
                    touched.add(index)
                    highest = max(highest, index)
                    key = ("TP", index)
                    if key not in event_keys:
                        events.append({"event": "TP", "target": index, "timestamp_ms": quote_ts,
                                       "price": price, "quote_side": exit_side})
                        event_keys.add(key)

            stop_hit = price <= stop if direction == "BUY" else price >= stop
            stop_was_hit = review.get("stop_loss_touched") is True
            if stop_hit and not stop_was_hit:
                events.append({"event": "SL", "timestamp_ms": quote_ts,
                               "price": price, "quote_side": exit_side})
            stop_touched = stop_was_hit or stop_hit
            if stop_touched:
                status = "STOP_AFTER_TP" + str(highest) if highest else "STOP_LOSS"
                terminal = True
            elif highest >= 3:
                status, terminal = "TP3_REACHED", True
            elif highest:
                status, terminal = "TP" + str(highest) + "_REACHED", False
            else:
                status, terminal = "OPEN", False

            updated = {
                **review,
                "status": status,
                "highest_target_reached": highest,
                "targets_touched": sorted(touched),
                "stop_loss_touched": stop_touched,
                "terminal": terminal,
                "method": "LIVE_BID_ASK_QUOTE",
                "quote_timestamp_ms": quote_ts,
                "quote_age_ms": quote_age,
                "quote_side": exit_side,
                "last_price": price,
                "updated_at_ms": now,
                "execution_result_confirmed": False,
                "note": "لمس سطح با مظنه زنده سمت قابل‌بستن؛ به معنی اجرای سفارش یا سود قطعی بروکر نیست.",
                "event_sequence": events[-24:],
            }
            db.execute(
                "UPDATE workspace_agent_signal_history SET review_json=?,updated_at_ms=? "
                "WHERE signal_id=? AND source='WORKSPACE_AGENT' AND workspace_project_id=?",
                (json.dumps(updated, ensure_ascii=False, separators=(",", ":")),
                 now, row["signal_id"], WORKSPACE_PROJECT_ID),
            )
            reviewed += 1
        db.commit()
    finally:
        db.close()
    return {"reviewed": reviewed, "stale_or_invalid": stale, "execution_enabled": False}

def get_workspace_agent_signal_history(limit: int = 100, symbol: str | None = None) -> dict[str, Any]:
    limit = max(1, min(300, int(limit)))
    now = int(time.time() * 1000)
    db = _connect()
    try:
        db.execute(
            "UPDATE workspace_agent_signal_history SET archived_at_ms=generated_at_ms+? "
            "WHERE source='WORKSPACE_AGENT' AND workspace_project_id=? AND archived_at_ms IS NULL AND generated_at_ms<=?",
            (ARCHIVE_AFTER_MS, WORKSPACE_PROJECT_ID, now - ARCHIVE_AFTER_MS),
        )
        if symbol:
            rows = db.execute(
                "SELECT * FROM workspace_agent_signal_history WHERE workspace_project_id=? AND source='WORKSPACE_AGENT' AND symbol=? AND archived_at_ms IS NOT NULL ORDER BY generated_at_ms DESC LIMIT ?",
                (WORKSPACE_PROJECT_ID, symbol.upper(), limit),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM workspace_agent_signal_history WHERE workspace_project_id=? AND source='WORKSPACE_AGENT' AND archived_at_ms IS NOT NULL ORDER BY generated_at_ms DESC LIMIT ?",
                (WORKSPACE_PROJECT_ID, limit),
            ).fetchall()
        db.commit()
        items = []
        for row in rows:
            try: item = json.loads(row["payload_json"])
            except (TypeError, ValueError): item = {}
            try: review = json.loads(row["review_json"])
            except (TypeError, ValueError): review = {}
            items.append({
                **item, "signal_id": row["signal_id"], "symbol": row["symbol"],
                "direction": row["direction"], "generated_at_ms": row["generated_at_ms"],
                "workspace_project_id": row["workspace_project_id"], "source": row["source"],
                "archived_at_ms": row["archived_at_ms"], "review": review,
                "outcome_status": review.get("status", "PENDING_REVIEW"),
                "performance_eligible": bool(row["performance_eligible"]),
                "execution_enabled": False,
            })
        return {"state": "AVAILABLE" if items else "EMPTY", "count": len(items),
                "items": items, "workspace_project_id": WORKSPACE_PROJECT_ID,
                "execution_enabled": False}
    finally:
        db.close()


def get_workspace_agent_signal_performance() -> dict[str, Any]:
    """Compute metrics only from explicitly approved, non-research Workspace outputs."""
    db = _connect()
    try:
        rows = db.execute(
            "SELECT signal_id,symbol,payload_json,review_json,engine_id FROM workspace_agent_signal_history "
            "WHERE workspace_project_id=? AND source='WORKSPACE_AGENT' AND performance_eligible=1",
            (WORKSPACE_PROJECT_ID,),
        ).fetchall()
        totals = {"total": 0, "wins": 0, "losses": 0, "pending": 0, "expired": 0, "ambiguous": 0, "partial_stop": 0,
                  "tp1": 0, "tp2": 0, "tp3": 0, "sl": 0}
        by_horizon: dict[str, dict] = {}
        by_engine: dict[str, dict] = {}
        r_values: list[float] = []
        touch_r_values: list[float] = []
        planned_rr: dict[int, list[float]] = {1: [], 2: [], 3: []}

        def bucket(target: dict, key: str) -> dict:
            return target.setdefault(key, {"total": 0, "wins": 0, "losses": 0, "pending": 0,
                                           "expired": 0, "ambiguous": 0, "partial_stop": 0,
                                           "tp1": 0, "tp2": 0, "tp3": 0, "sl": 0})

        for row in rows:
            try: item = json.loads(row["payload_json"])
            except (TypeError, ValueError): item = {}
            try: review = json.loads(row["review_json"])
            except (TypeError, ValueError): review = {}
            status = str(review.get("status") or "PENDING").upper()
            highest = int(review.get("highest_target_reached") or 0)
            terminal = bool(review.get("terminal"))
            horizon = str(item.get("horizon") or item.get("card_type") or "UNKNOWN").upper()
            engine = str(row["engine_id"] or item.get("engine_id") or item.get("engine") or "UNKNOWN")
            try:
                entry, stop = float(item.get("entry")), float(item.get("stop_loss"))
                targets = [float(x) for x in (item.get("take_profits") or [])]
                risk = abs(entry - stop)
                if risk > 0:
                    for idx, target_price in enumerate(targets[:3], start=1):
                        planned_rr[idx].append(abs(target_price - entry) / risk)
                    if terminal and status.startswith("TP") and highest > 0 and len(targets) >= highest:
                        touch_r_values.append(abs(targets[highest - 1] - entry) / risk)
                    elif terminal and status == "STOP_LOSS":
                        touch_r_values.append(-1.0)
            except (TypeError, ValueError, OverflowError):
                pass
            for target in (totals, bucket(by_horizon, horizon), bucket(by_engine, engine)):
                target["total"] += 1
                target["tp1"] += int(highest >= 1)
                target["tp2"] += int(highest >= 2)
                target["tp3"] += int(highest >= 3)
                target["sl"] += int(status == "STOP_LOSS" or status.startswith("STOP_AFTER_TP"))
                if terminal and status.startswith("TP") and ("REACHED" in status or "HIT" in status):
                    target["wins"] += 1
                elif terminal and status == "STOP_LOSS":
                    target["losses"] += 1
                elif status.startswith("STOP_AFTER_TP"):
                    # Partial target(s) were reached before the stop; do not call it
                    # a clean win/loss without a validated partial-close policy.
                    target["partial_stop"] += 1
                elif status == "AMBIGUOUS_SAME_CANDLE":
                    target["pending"] += 1
                    target["ambiguous"] += 1
                elif status == "EXPIRED":
                    target["expired"] += 1
                else:
                    target["pending"] += 1
            r = review.get("realized_r_multiple")
            try:
                value = float(r)
                if value == value and abs(value) != float("inf"):
                    r_values.append(value)
            except (TypeError, ValueError, OverflowError):
                pass

        total = totals["total"]
        return {
            "workspace_project_id": WORKSPACE_PROJECT_ID,
            "source": "WORKSPACE_AGENT_ONLY",
            **totals,
            "win_rate_pct": round(totals["wins"] / (totals["wins"] + totals["losses"]) * 100, 2)
                if totals["wins"] + totals["losses"] else None,
            "average_realized_r": round(sum(r_values) / len(r_values), 4) if r_values else None,
            "average_touch_r_proxy": round(sum(touch_r_values) / len(touch_r_values), 4) if touch_r_values else None,
            "average_planned_rr_tp1": round(sum(planned_rr[1]) / len(planned_rr[1]), 4) if planned_rr[1] else None,
            "average_planned_rr_tp2": round(sum(planned_rr[2]) / len(planned_rr[2]), 4) if planned_rr[2] else None,
            "average_planned_rr_tp3": round(sum(planned_rr[3]) / len(planned_rr[3]), 4) if planned_rr[3] else None,
            "average_profit_loss": None,
            "profit_loss_note": "No broker execution/fill ledger is connected; monetary P/L is not asserted from candle touches.",
            "by_horizon": by_horizon, "by_engine": by_engine,
            "research_excluded": db.execute(
                "SELECT COUNT(*) FROM workspace_agent_signal_history WHERE workspace_project_id=? AND source='WORKSPACE_AGENT' AND performance_eligible=0",
                (WORKSPACE_PROJECT_ID,),
            ).fetchone()[0],
            "execution_enabled": False,
        }
    finally:
        db.close()
