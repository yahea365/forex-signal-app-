"""Workspace-only durable signal history and TP/SL outcome ledger.

Only candidate cards produced by this Workspace Agent are admitted. ELIA QUANT
bridge signals and protection events are deliberately excluded from this journal.
"""
from __future__ import annotations

import json
import hashlib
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
        card_type = str(card.get("card_type") or "").upper()
        facts = card.get("facts") if isinstance(card.get("facts"), dict) else {}
        candidate = facts.get("candidate") if isinstance(facts.get("candidate"), dict) else None
        direction = str((candidate or {}).get("direction") or facts.get("direction") or "").upper()
        if direction not in {"BUY", "SELL"}:
            direction = "UNKNOWN"
        if symbol not in _ALLOWED_SYMBOLS or card_type not in {"SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT"}:
            continue
        horizon = "REVERSAL" if card_type == "FUTURE_TURNING_POINT" else card_type
        candidate = candidate or {}
        sid = str(candidate.get("candidate_id") or candidate.get("signal_id") or candidate.get("id") or "").strip()
        if not sid:
            identity = "|".join(str(x or "") for x in (
                symbol, card_type, facts.get("timeframe"), facts.get("source_candle_ts"),
                candidate.get("source_candle_ts"), candidate.get("signal_created_ms"),
                candidate.get("direction"), candidate.get("entry"), candidate.get("stop_loss"),
                json.dumps(candidate.get("take_profits") or [], separators=(",", ":")),
                facts.get("last_close"), facts.get("trend"), facts.get("recent_support_zone_low"),
                facts.get("recent_resistance_zone_high"),
            ))
            sid = "workspace-card:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
        created_raw = candidate.get("generated_at_ms") or candidate.get("signal_created_ms") or candidate.get("created_ms") or candidate.get("source_candle_ts") or generated
        item = {
            **(candidate if candidate else facts),
            "signal_id": sid,
            "candidate_id": sid,
            "symbol": symbol,
            "direction": direction,
            "horizon": horizon,
            "card_type": card_type,
            "engine_id": str(candidate.get("engine_id") or candidate.get("engine") or card_type),
            "generated_at_ms": _to_ms(created_raw, generated),
            "workspace_project_id": WORKSPACE_PROJECT_ID,
            "source": "WORKSPACE_AGENT",
            "evidence_state": "RESEARCH_ONLY",
            "decision": "OBSERVE_ONLY",
            "performance_eligible": _performance_eligible(candidate, card) if candidate else False,
            "execution_enabled": False,
        }
        if not candidate:
            item.update({
                "entry": None, "stop_loss": None, "take_profits": [],
                "review": {"status": "OBSERVATION_ONLY", "terminal": True,
                           "note": "این کارت مشاهده پژوهشی است؛ سطوح معتبر ورود/حدضرر/اهداف برای ارزیابی TP/SL ندارد."},
            })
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
            review = old_review if isinstance(old_review, dict) and old_review else (
                item.get("review") if isinstance(item.get("review"), dict) else {}
            )
            has_valid_levels = False
            try:
                entry = float(item.get("entry"))
                stop = float(item.get("stop_loss"))
                targets = [float(x) for x in (item.get("take_profits") or [])]
                direction = str(item.get("direction") or "").upper()
                has_valid_levels = bool(
                    entry > 0 and stop > 0 and 1 <= len(targets) <= 3
                    and all(x > 0 for x in targets)
                    and ((direction == "BUY" and stop < entry and all(x > entry for x in targets))
                         or (direction == "SELL" and stop > entry and all(x < entry for x in targets)))
                )
            except (TypeError, ValueError, OverflowError):
                has_valid_levels = False
            if not has_valid_levels:
                item.update({"entry": None, "stop_loss": None, "take_profits": [],
                             "performance_eligible": False})
                review = {"status": "OBSERVATION_ONLY", "terminal": True,
                          "note": "این خروجی مشاهده پژوهشی است و سطوح معتبر ورود/حدضرر/اهداف برای ارزیابی TP/SL ندارد."}
            elif not review:
                review = {"status": "WAITING_FOR_CLOSED_BAR", "terminal": False,
                          "method": "CLOSED_OHLC_PROXY",
                          "note": "نامزد در دفتر تاریخچه ثبت شد؛ تا دریافت کندل بسته و معتبر، نتیجه TP/SL باز می‌ماند."}
            item["review"] = review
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
                db.execute(
                    "UPDATE workspace_agent_signal_history SET review_json=?,updated_at_ms=? WHERE signal_id=? AND source='WORKSPACE_AGENT' AND workspace_project_id=?",
                    (json.dumps(review, ensure_ascii=False, separators=(",", ":")), now, sid, WORKSPACE_PROJECT_ID),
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
                "SELECT * FROM workspace_agent_signal_history WHERE workspace_project_id=? AND source='WORKSPACE_AGENT' AND archived_at_ms IS NOT NULL AND symbol=? ORDER BY generated_at_ms DESC LIMIT ?",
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
                "archived_at_ms": row["archived_at_ms"], "archive_state": "ARCHIVED" if row["archived_at_ms"] is not None else "ACTIVE", "review": review,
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
