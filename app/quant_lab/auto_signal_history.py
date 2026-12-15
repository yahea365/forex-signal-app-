"""Persistent ELIA QUANT signal lifecycle and operational exit-alert tracker."""
from __future__ import annotations
import hashlib, json, os, sqlite3, time, uuid, math
from pathlib import Path
from typing import Any

def _path(path: str | None = None) -> str:
    return path or os.environ.get("ELIA_QUANT_SIGNAL_DB", "/data/elia_quant_signal_history.sqlite3")

def _connect(path: str | None = None):
    db = _path(path)
    if db != ":memory:":
        Path(db).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db, timeout=30)
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS signals(
      id TEXT PRIMARY KEY, created_ms INTEGER NOT NULL, updated_ms INTEGER NOT NULL,
      symbol TEXT NOT NULL, cycle TEXT NOT NULL, engine TEXT NOT NULL,
      direction TEXT NOT NULL, entry REAL NOT NULL, stop_loss REAL,
      take_profits_json TEXT NOT NULL, current_target INTEGER NOT NULL DEFAULT 0,
      status TEXT NOT NULL, outcome_price REAL, reason TEXT,
      fingerprint TEXT NOT NULL, raw_json TEXT NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_signals_created ON signals(created_ms DESC)")
    con.execute("""CREATE TABLE IF NOT EXISTS scans(
      id INTEGER PRIMARY KEY AUTOINCREMENT, created_ms INTEGER NOT NULL,
      snapshot_signature TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
      signal_count INTEGER NOT NULL, quote_summary_json TEXT NOT NULL,
      analysis_summary_json TEXT NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_scans_created ON scans(created_ms DESC)")
    con.execute("""CREATE TABLE IF NOT EXISTS signal_events(
      id TEXT PRIMARY KEY, created_ms INTEGER NOT NULL, symbol TEXT NOT NULL,
      signal_id TEXT, event_type TEXT NOT NULL, previous_direction TEXT,
      proposed_direction TEXT, price REAL, message TEXT NOT NULL,
      details_json TEXT NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_signal_events_created ON signal_events(created_ms DESC)")
    con.commit()
    return con

def _price(snapshot: dict[str, Any], symbol: str, direction: str) -> float | None:
    q = ((snapshot.get("quotes") or {}).get(symbol) or {})
    try:
        # Exit side: BUY closes at bid; SELL closes at ask.
        value = float(q["bid"] if direction == "BUY" else q["ask"])
        return value if value > 0 else None
    except (KeyError, TypeError, ValueError):
        return None

def _finite_price(value: Any) -> float | None:
    try:
        number = float(value)
        return number if number > 0 and math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None

def _crossed(direction: str, price: float, level: float, is_stop: bool) -> bool:
    if direction == "BUY":
        return price <= level if is_stop else price >= level
    return price >= level if is_stop else price <= level

def _valid_initial_geometry(direction: str, entry: Any, stop_loss: Any,
                            targets: list[Any] | tuple[Any, ...]) -> bool:
    """Fail closed on the original SL/TP geometry; trailing stops are checked separately."""
    entry_price = _finite_price(entry)
    stop_price = _finite_price(stop_loss)
    target_prices = [_finite_price(value) for value in (targets or [])]
    if entry_price is None or stop_price is None or not target_prices or any(v is None for v in target_prices):
        return False
    side = str(direction or "").upper()
    if side == "BUY":
        return stop_price < entry_price and all(v > entry_price for v in target_prices)
    if side == "SELL":
        return stop_price > entry_price and all(v < entry_price for v in target_prices)
    return False


def _quarantine_invalid_history_rows(con: sqlite3.Connection, now: int) -> list[dict[str, Any]]:
    """Remove invalid initial-stop records from live evaluation and true-SL statistics."""
    rows = con.execute(
        "SELECT * FROM signals WHERE status IN ('OPEN','TP1','TP2','SL')"
    ).fetchall()
    transitions: list[dict[str, Any]] = []
    for row in rows:
        try:
            raw = json.loads(row["raw_json"])
        except (TypeError, ValueError):
            raw = {}
        try:
            targets = json.loads(row["take_profits_json"])
        except (TypeError, ValueError):
            targets = []
        initial_stop = raw.get("stop_loss", row["stop_loss"])
        if _valid_initial_geometry(row["direction"], row["entry"], initial_stop, targets):
            continue
        previous_status = str(row["status"])
        integrity = {
            "state": "INVALID_STOP_GEOMETRY",
            "previous_status": previous_status,
            "initial_stop_loss": initial_stop,
            "entry": row["entry"],
            "direction": row["direction"],
            "detected_at_ms": now,
            "outcome_not_reconstructed": True,
        }
        raw["history_integrity"] = integrity
        reason = "حد ضرر اولیه نسبت به ورود/جهت سیگنال نامعتبر بوده؛ نتیجهٔ این رکورد قابل اتکا نیست."
        con.execute(
            "UPDATE signals SET status='INVALID_STOP_GEOMETRY',raw_json=?,updated_ms=?,reason=? WHERE id=?",
            (json.dumps(raw, ensure_ascii=False), now, reason, row["id"]),
        )
        event_id = str(uuid.uuid4())
        con.execute(
            """INSERT INTO signal_events
            (id,created_ms,symbol,signal_id,event_type,previous_direction,proposed_direction,price,message,details_json)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (event_id, now, row["symbol"], row["id"], "INVALID_STOP_GEOMETRY",
             row["direction"], None, None, reason, json.dumps(integrity, ensure_ascii=False)),
        )
        transitions.append({
            "id": row["id"], "symbol": row["symbol"], "direction": row["direction"],
            "status": "INVALID_STOP_GEOMETRY", "previous_status": previous_status,
            "reason": reason, "updated_ms": now,
        })
    return transitions

def update_signal_history(analysis: dict[str, Any], snapshot: dict[str, Any],
                          path: str | None = None) -> dict[str, Any]:
    now = int(time.time() * 1000)
    con = _connect(path)
    created = []
    transitions = []
    reversal_alerts = []
    exit_events = []
    try:
        # Quarantine legacy records whose original stop/targets violate their direction.
        # This includes old false-SL rows; no winning outcome is invented without tick replay.
        transitions.extend(_quarantine_invalid_history_rows(con, now))
        # First resolve currently open records using the latest executable quote side.
        rows = con.execute("SELECT * FROM signals WHERE status IN ('OPEN','TP1','TP2')").fetchall()
        for row in rows:
            targets = json.loads(row["take_profits_json"])
            target_index = int(row["current_target"])
            stop = row["stop_loss"]
            status = row["status"]
            new_status = status
            reason = None
            raw = json.loads(row["raw_json"])
            # Evaluate the operational Exit Committee on every fresh quote cycle.
            # Actions are surfaced as phone/dashboard alerts; no broker order is sent.
            exit_committee = None
            try:
                from .exit_committee import evaluate_exit_committee
                symbol_bars = (snapshot.get("bars") or {}).get(row["symbol"]) or {}
                exit_committee = evaluate_exit_committee(
                    symbol_bars, row["direction"], stop,
                    news=snapshot.get("news"), now_ms=snapshot.get("now_ms") or now
                )
            except Exception:
                exit_committee = {"version": "elia-exit-committee-v2", "state": "UNAVAILABLE", "action": "UNAVAILABLE",
                                  "execution_enabled": False, "broker_order_sent": False, "can_close_position": False}
            prior_exit = raw.get("exit_committee") or {}
            candidate = ((exit_committee.get("components") or {}).get("atr_chandelier") or {}).get("candidate_stop")
            proposed_stop = _finite_price(candidate)
            accepted_stop = False
            # A trailing update may cross entry after profit protection, but it may
            # only tighten: BUY stop never moves down; SELL stop never moves up.
            if proposed_stop is not None and stop is not None:
                quote_price = _price(snapshot, row["symbol"], row["direction"])
                improves = (proposed_stop >= float(stop) if row["direction"] == "BUY"
                            else proposed_stop <= float(stop))
                # Keep the trailing stop behind the executable quote. A proposed
                # stop already crossed by price is not a valid new trailing level.
                safely_behind_market = (
                    quote_price is not None and
                    (proposed_stop < quote_price if row["direction"] == "BUY"
                     else proposed_stop > quote_price)
                )
                if improves and safely_behind_market:
                    stop = proposed_stop
                    accepted_stop = True
                else:
                    exit_committee["candidate_stop_rejected"] = True
                    exit_committee["candidate_stop_rejected_reason"] = (
                        "NOT_TIGHTER" if not improves else "NOT_BEHIND_EXECUTABLE_PRICE"
                    )
            raw["exit_committee"] = exit_committee
            if accepted_stop:
                trail = raw.get("trailing_stop") or {
                    "initial_stop_loss": raw.get("initial_stop_loss", row["stop_loss"]),
                    "updates_count": 0
                }
                trail["current_stop"] = stop
                trail["updated_ms"] = now
                trail["updates_count"] = int(trail.get("updates_count") or 0) + 1
                trail["last_candidate_stop"] = proposed_stop
                raw["trailing_stop"] = trail
            con.execute("UPDATE signals SET stop_loss=?,raw_json=?,updated_ms=? WHERE id=?",
                        (stop, json.dumps(raw, ensure_ascii=False), now, row["id"]))
            changed = (prior_exit.get("action") != exit_committee.get("action")
                       or (accepted_stop and
                           (row["stop_loss"] is None or abs(stop - float(row["stop_loss"])) > 1e-10)))
            if changed and exit_committee.get("state") not in ("HOLD", "UNAVAILABLE", None):
                event_type = ("EXIT_NOW" if exit_committee.get("action") == "EXIT_NOW"
                              else "EXIT_COMMITTEE_UPDATE")
                message = str(exit_committee.get("action_label_fa") or
                              ("کمیته خروج: " + str(exit_committee.get("action") or exit_committee.get("state"))))
                if exit_committee.get("manual_execution_required"):
                    message += " اقدام دستی لازم است؛ هیچ سفارش کارگزاری ارسال نشده است."
                event_id = str(uuid.uuid4())
                con.execute("""INSERT INTO signal_events
                  (id,created_ms,symbol,signal_id,event_type,previous_direction,proposed_direction,price,message,details_json)
                  VALUES(?,?,?,?,?,?,?,?,?,?)""",
                  (event_id, now, row["symbol"], row["id"], event_type, row["direction"],
                   None, _price(snapshot, row["symbol"], row["direction"]), message,
                   json.dumps(exit_committee, ensure_ascii=False)))
                exit_events.append({"id": event_id, "symbol": row["symbol"], "event": event_type,
                                    "signal_id": row["id"], "message": message,
                                    "details": exit_committee})
            # Resolve price-based TP/SL before advisory committee exits. A valid
            # target/stop touch must never be hidden by EXIT_NOW on the same poll.
            price = _price(snapshot, row["symbol"], row["direction"])
            if price is None:
                continue
            # Conservative ordering: a quote beyond SL is recorded as SL.
            # A single quote cannot prove the intraperiod order of SL/TP.
            if stop is not None and _crossed(row["direction"], price, float(stop), True):
                new_status, reason = "SL", "حد ضرر لمس شد"
            else:
                # One polling interval may jump across several target levels.
                while target_index < len(targets) and _crossed(
                    row["direction"], price, float(targets[target_index]), False
                ):
                    target_index += 1
                if target_index > int(row["current_target"]):
                    if target_index >= len(targets):
                        new_status = f"TP{target_index}_DONE"
                        reason = f"تمام {target_index} هدف لمس شد"
                    else:
                        new_status = f"TP{target_index}"
                        reason = f"هدف {target_index} لمس شد"
                elif exit_committee.get("action") == "EXIT_NOW":
                    # Multi-factor manual-risk exit is considered only when neither
                    # the current stop nor the next target was touched.
                    new_status, reason = "EXIT_BY_COMMITTEE", str(
                        exit_committee.get("action_label_fa") or "خروج توسط کمیته خروج"
                    )
            if new_status != status:
                con.execute("UPDATE signals SET status=?,current_target=?,updated_ms=?,outcome_price=?,reason=? WHERE id=?",
                    (new_status, target_index, now, price, reason, row["id"]))
                transitions.append({"id": row["id"], "symbol": row["symbol"], "direction": row["direction"],
                                    "status": new_status, "price": price, "reason": reason, "updated_ms": now})
                if int(row["current_target"]) < 1 and target_index >= 1:
                    # TP1 is a recommendation point, not an automatic stop change/order.
                    message = "هدف اول لمس شد؛ توصیه: حد ضرر را با بررسی قیمت اجرایی و ساختار بازار به نقطه امن منتقل و تریلینگ را فعال/به‌روزرسانی کن."
                    event_id = str(uuid.uuid4())
                    recommendation = {
                        "recommendation": "TRAILING_STOP_REVIEW",
                        "target_reached": "TP1",
                        "manual_confirmation_required": True,
                        "execution_enabled": False,
                        "broker_order_sent": False,
                        "price": price,
                    }
                    con.execute("""INSERT INTO signal_events
                      (id,created_ms,symbol,signal_id,event_type,previous_direction,proposed_direction,price,message,details_json)
                      VALUES(?,?,?,?,?,?,?,?,?,?)""",
                      (event_id, now, row["symbol"], row["id"], "TP1_TRAILING_RECOMMENDATION",
                       row["direction"], row["direction"], price, message,
                       json.dumps(recommendation, ensure_ascii=False)))
                    exit_events.append({"id": event_id, "symbol": row["symbol"],
                        "event": "TP1_TRAILING_RECOMMENDATION", "signal_id": row["id"],
                        "message": message, "details": recommendation})
        # Archive baseline signals and independent scalp-engine BUY/SELL decisions
        # through one lifecycle path. The scalp engine is advisory-only, but its
        # issued candidates must still be visible and monitored in this history.
        signals_by_symbol = {
            str(symbol).upper(): list((item or {}).get("signals") or [])
            for symbol, item in (analysis.get("symbols") or {}).items()
            if isinstance(item, dict)
        }
        scalp_symbols = ((analysis.get("scalping") or {}).get("symbols") or {})
        for scalp_symbol, scalp_item in scalp_symbols.items():
            decision = (scalp_item or {}).get("decision") or {}
            direction = str(decision.get("action") or "").upper()
            target = decision.get("target") or {}
            if direction not in ("BUY", "SELL") or not isinstance(target, dict):
                continue
            signals_by_symbol.setdefault(str(scalp_symbol).upper(), []).append({
                "direction": direction,
                "entry": target.get("entry"),
                "stop_loss": target.get("sl_price"),
                "take_profits": [target.get("tp_price")] if target.get("tp_price") is not None else [],
                "cycle": "SCALP",
                "engine": "SCALP-INDEPENDENT",
                "source": "SCALP_ENGINE",
                "decision_id": decision.get("decision_id"),
                "confidence": decision.get("confidence"),
                "reason_codes": decision.get("reason_codes") or [],
                "meta_decision": {"state": "ACCEPTED"},
                "execution_enabled": False,
            })
        # Insert only genuinely new engine-specific signals. Identical active setups are deduplicated.
        for symbol, signals in signals_by_symbol.items():
            for sig in signals:
                meta_state = str((sig.get("meta_decision") or {}).get("state") or "ACCEPTED").upper()
                if meta_state in ("WATCHLIST", "REJECTED", "VETOED"):
                    continue
                direction = str(sig.get("direction", "")).upper()
                if direction not in ("BUY", "SELL"):
                    continue
                try:
                    entry = _finite_price(sig.get("entry"))
                    if entry is None:
                        continue
                    stop = _finite_price(sig.get("stop_loss"))
                    raw_targets = sig.get("take_profits") or []
                    targets = [_finite_price(x) for x in raw_targets]
                    geometry_valid = _valid_initial_geometry(direction, entry, stop, targets)
                    # Preserve every actually issued directional signal in the archive.
                    # Bad/missing SL or TP geometry is quarantined, never silently dropped
                    # and never evaluated as a genuine stop-loss result.
                    targets = [value for value in targets if value is not None]
                except (KeyError, TypeError, ValueError):
                    continue
                cycle = str(sig.get("cycle") or sig.get("engine") or "SCALP").upper()
                engine = str(sig.get("engine") or cycle).upper()
                # One active SWING direction per pair across engines. Opposite proposals
                # alert first and cannot replace the thesis until independent confirmation.
                if cycle == "SWING":
                    active_swing = con.execute(
                        "SELECT * FROM signals WHERE symbol=? AND cycle='SWING' AND status IN ('OPEN','TP1','TP2') ORDER BY created_ms DESC LIMIT 1",
                        (symbol,)
                    ).fetchone()
                    if active_swing and active_swing["direction"] != direction:
                        confirmation = sig.get("reversal_confirmation") or {}
                        if not bool(confirmation.get("confirmed")):
                            already = con.execute(
                                "SELECT id FROM signal_events WHERE signal_id=? AND event_type='REVERSAL_WATCH' AND proposed_direction=?",
                                (active_swing["id"], direction)
                            ).fetchone()
                            if not already:
                                message = "هشدار احتمال برگشت روند؛ سیگنال سویینگ قبلی هنوز معتبر است و سیگنال معکوس صادر نشد."
                                event_id = str(uuid.uuid4())
                                con.execute("""INSERT INTO signal_events
                                  (id,created_ms,symbol,signal_id,event_type,previous_direction,proposed_direction,price,message,details_json)
                                  VALUES(?,?,?,?,?,?,?,?,?,?)""",
                                  (event_id, now, symbol, active_swing["id"], "REVERSAL_WATCH",
                                   active_swing["direction"], direction, _price(snapshot, symbol, direction),
                                   message, json.dumps(confirmation, ensure_ascii=False)))
                                reversal_alerts.append({"id": event_id, "symbol": symbol,
                                  "event": "REVERSAL_WATCH", "previous_direction": active_swing["direction"],
                                  "proposed_direction": direction, "message": message,
                                  "signal_id": active_swing["id"], "details": confirmation})
                            continue
                        old_price = _price(snapshot, symbol, active_swing["direction"])
                        close_reason = "ابطال سیگنال سویینگ قبلی پس از تأیید برگشت ساختار بازار"
                        con.execute("UPDATE signals SET status='INVALIDATED',updated_ms=?,outcome_price=?,reason=? WHERE id=?",
                                    (now, old_price, close_reason, active_swing["id"]))
                        transitions.append({"id": active_swing["id"], "symbol": symbol,
                          "direction": active_swing["direction"], "status": "INVALIDATED",
                          "price": old_price, "reason": close_reason, "updated_ms": now})
                        event_id = str(uuid.uuid4())
                        message = "برگشت روند تأیید شد؛ سیگنال سویینگ قبلی باطل شد."
                        con.execute("""INSERT INTO signal_events
                          (id,created_ms,symbol,signal_id,event_type,previous_direction,proposed_direction,price,message,details_json)
                          VALUES(?,?,?,?,?,?,?,?,?,?)""",
                          (event_id, now, symbol, active_swing["id"], "REVERSAL_CONFIRMED",
                           active_swing["direction"], direction, old_price, message,
                           json.dumps(confirmation, ensure_ascii=False)))
                        reversal_alerts.append({"id": event_id, "symbol": symbol,
                          "event": "REVERSAL_CONFIRMED", "previous_direction": active_swing["direction"],
                          "proposed_direction": direction, "message": message,
                          "signal_id": active_swing["id"], "details": confirmation})
                # Existing active setup and cooldown still deduplicate same-direction entries.
                # Deduplicate only the same active setup. A changed entry/SL/TP
                # is a new issued signal and must enter the archive immediately,
                # including SCALP signals; no time cooldown may suppress it.
                fp = "|".join((symbol, cycle, engine, direction))
                active_rows = con.execute(
                    "SELECT entry FROM signals WHERE fingerprint=? AND status IN ('OPEN','TP1','TP2')",
                    (fp,)
                ).fetchall()
                # Small quote/tick drift in the same live setup is not a new signal.
                # A materially changed entry is archived immediately; no time cooldown.
                tick_tolerance = 0.02 if str(symbol).upper() == "USDJPY" else 0.0002
                if any(abs(float(active["entry"]) - entry) <= tick_tolerance
                       for active in active_rows):
                    continue
                ident = str(uuid.uuid4())
                archived_status = "OPEN" if geometry_valid else "INVALID_STOP_GEOMETRY"
                archived_reason = None if geometry_valid else "سیگنال صادرشده با هندسه حد ضرر/اهداف نامعتبر یا ناقص آرشیو شد؛ نتیجه آن به‌عنوان برد/باخت محاسبه نمی‌شود."
                raw_record = dict(sig)
                raw_record["initial_stop_loss"] = stop
                raw_record["trailing_stop"] = {
                    "initial_stop_loss": stop, "current_stop": stop,
                    "updated_ms": None, "updates_count": 0
                }
                if not geometry_valid:
                    raw_record["history_integrity"] = {
                        "state": "INVALID_STOP_GEOMETRY",
                        "detected_at_ms": now,
                        "outcome_not_reconstructed": True
                    }
                con.execute("""INSERT INTO signals(id,created_ms,updated_ms,symbol,cycle,engine,direction,entry,
                  stop_loss,take_profits_json,current_target,status,fingerprint,raw_json,reason)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (ident, now, now, symbol, cycle, engine, direction, entry, stop,
                   json.dumps(targets), 0, archived_status, fp, json.dumps(raw_record, ensure_ascii=False), archived_reason))
                created.append({"id": ident, "symbol": symbol, "cycle": cycle, "engine": engine,
                                "direction": direction, "entry": entry, "stop_loss": stop,
                                "take_profits": targets, "status": archived_status, "created_ms": now})
        con.commit()
    finally:
        con.close()
    return {"created": created, "transitions": transitions, "reversal_alerts": reversal_alerts,
            "exit_events": exit_events, "created_count": len(created), "transition_count": len(transitions),
            "reversal_alert_count": len(reversal_alerts), "exit_event_count": len(exit_events),
            "execution_enabled": False}

def list_signal_history(limit: int = 100, since_ms: int = 0, path: str | None = None) -> dict[str, Any]:
    con = _connect(path)
    try:
        rows = con.execute("SELECT * FROM signals WHERE created_ms>=? ORDER BY created_ms DESC LIMIT ?",
                           (int(since_ms), max(1, min(int(limit), 10000)))).fetchall()
        total = con.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
        open_count = con.execute("SELECT COUNT(*) FROM signals WHERE status IN ('OPEN','TP1','TP2')").fetchone()[0]
        events = con.execute("SELECT * FROM signal_events ORDER BY created_ms DESC LIMIT ?",
                             (max(1, min(int(limit), 100)),)).fetchall()
        # Aggregate each signal-producing engine independently across the full archive.
        all_rows = con.execute("SELECT engine,cycle,status,current_target,raw_json FROM signals").fetchall()
        engine_stats: dict[str, dict[str, Any]] = {}
        for record in all_rows:
            try:
                raw = json.loads(record["raw_json"])
            except (TypeError, ValueError):
                raw = {}
            source = str(raw.get("source") or "")
            motor_id = str(raw.get("motor_id") or (
                "Q-MOE" if source == "QUANT_FX_MOE"
                else "CORE-" + str(record["cycle"] or record["engine"] or "SCALP").upper()
            ))
            stats = engine_stats.setdefault(motor_id, {
                "motor_id": motor_id, "total": 0, "open": 0, "tp1_reached": 0,
                "tp2_reached": 0, "tp3_completed": 0, "stop_losses": 0,
                "invalid_stop_geometry": 0, "invalidated": 0, "expired": 0, "exit_by_committee": 0,
            })
            status = str(record["status"] or "").upper()
            target = int(record["current_target"] or 0)
            stats["total"] += 1
            stats["open"] += int(status in ("OPEN", "TP1", "TP2"))
            stats["tp1_reached"] += int(target >= 1)
            stats["tp2_reached"] += int(target >= 2)
            stats["tp3_completed"] += int(status == "TP3_DONE" or target >= 3)
            stats["stop_losses"] += int(status == "SL")
            stats["invalid_stop_geometry"] += int(status == "INVALID_STOP_GEOMETRY")
            stats["invalidated"] += int(status == "INVALIDATED")
            stats["expired"] += int(status == "EXPIRED")
            stats["exit_by_committee"] += int(status == "EXIT_BY_COMMITTEE")
        for stats in engine_stats.values():
            resolved = stats["tp3_completed"] + stats["stop_losses"]
            stats["tp3_completion_rate_pct"] = round(100 * stats["tp3_completed"] / resolved, 1) if resolved else None

        items = []
        for r in rows:
            try:
                raw = json.loads(r["raw_json"])
            except (TypeError, ValueError):
                raw = {}
            source = str(raw.get("source") or "")
            motor_id = str(raw.get("motor_id") or (
                "Q-MOE" if source == "QUANT_FX_MOE"
                else "CORE-" + str(r["cycle"] or r["engine"] or "SCALP").upper()
            ))
            items.append({"id": r["id"], "created_ms": r["created_ms"], "updated_ms": r["updated_ms"],
              "symbol": r["symbol"], "cycle": r["cycle"], "engine": r["engine"], "direction": r["direction"],
              "motor_id": motor_id, "source": source or "BASE_ENGINE",
              "model_version": raw.get("model_version"), "motor_observers": raw.get("motor_observers") or [],
              "entry": r["entry"], "stop_loss": r["stop_loss"], "take_profits": json.loads(r["take_profits_json"]),
              "current_target": r["current_target"], "status": r["status"], "outcome_price": r["outcome_price"],
              "reason": r["reason"], "initial_stop_loss": raw.get("initial_stop_loss", r["stop_loss"]),
              "trailing_stop": raw.get("trailing_stop") or {},
              "exit_committee": raw.get("exit_committee") or {},
              "history_integrity": raw.get("history_integrity") or {}})
    finally:
        con.close()
    return {"total": total, "open": open_count, "items": items,
            "engine_stats": sorted(engine_stats.values(), key=lambda x: x["motor_id"]),
            "events": [{"id": e["id"], "created_ms": e["created_ms"], "symbol": e["symbol"],
              "signal_id": e["signal_id"], "event": e["event_type"],
              "previous_direction": e["previous_direction"], "proposed_direction": e["proposed_direction"],
              "price": e["price"], "message": e["message"],
              "details": json.loads(e["details_json"])} for e in events],
            "execution_enabled": False}

def clear_all_history(path: str | None = None) -> dict[str, int]:
    """Clear ELIA QUANT signal, event and scan history only; never touches market data."""
    con = _connect(path)
    try:
        counts = {
            "signals": int(con.execute("SELECT COUNT(*) FROM signals").fetchone()[0]),
            "events": int(con.execute("SELECT COUNT(*) FROM signal_events").fetchone()[0]),
            "scans": int(con.execute("SELECT COUNT(*) FROM scans").fetchone()[0]),
        }
        con.execute("DELETE FROM signals")
        con.execute("DELETE FROM signal_events")
        con.execute("DELETE FROM scans")
        con.execute("DELETE FROM sqlite_sequence WHERE name='scans'")
        con.commit()
        return counts
    finally:
        con.close()


def record_scan(analysis: dict[str, Any], snapshot: dict[str, Any],
                signature: str, path: str | None = None) -> dict[str, Any]:
    now = int(time.time() * 1000)
    symbols = analysis.get("symbols") or {}
    signal_count = sum(len(item.get("signals") or []) for item in symbols.values())
    quotes = {}
    for symbol, quote in (snapshot.get("quotes") or {}).items():
        if isinstance(quote, dict):
            quotes[symbol] = {"bid": quote.get("bid"), "ask": quote.get("ask"),
                              "ts": quote.get("ts"), "source": quote.get("source")}
    core = analysis.get("eight_core") or {}
    core_summary = core.get("summary", {}) if isinstance(core, dict) else {}
    summary = {"symbols": {symbol: {"status": item.get("market_status", item.get("status", "WAIT")),
                                    "signals": len(item.get("signals") or []),
                                    "blocked_reasons": item.get("blocked_reasons") or []}
                           for symbol, item in symbols.items() if isinstance(item, dict)},
               "eight_core": core_summary if isinstance(core_summary, dict) else {}}
    con = _connect(path)
    try:
        cur = con.execute("""INSERT OR IGNORE INTO scans(created_ms,snapshot_signature,status,
          signal_count,quote_summary_json,analysis_summary_json) VALUES(?,?,?,?,?,?)""",
          (now, signature, str(analysis.get("status") or "WAIT"), signal_count,
           json.dumps(quotes, ensure_ascii=False), json.dumps(summary, ensure_ascii=False)))
        con.execute("DELETE FROM scans WHERE id NOT IN (SELECT id FROM scans ORDER BY created_ms DESC LIMIT 1000)")
        con.commit()
        return {"recorded": cur.rowcount == 1, "created_ms": now, "signal_count": signal_count}
    finally:
        con.close()

def list_scan_history(limit: int = 100, path: str | None = None) -> dict[str, Any]:
    con = _connect(path)
    try:
        rows = con.execute("SELECT * FROM scans ORDER BY created_ms DESC LIMIT ?",
                           (max(1, min(int(limit), 300)),)).fetchall()
        total = con.execute("SELECT COUNT(*) FROM scans").fetchone()[0]
        items = [{"id": r["id"], "created_ms": r["created_ms"], "status": r["status"],
                  "signal_count": r["signal_count"],
                  "quotes": json.loads(r["quote_summary_json"]),
                  "summary": json.loads(r["analysis_summary_json"])} for r in rows]
    finally:
        con.close()
    return {"total": total, "items": items, "execution_enabled": False}


def record_signal_decisions(analysis: dict[str, Any], signature: str,
                            path: str | None = None) -> dict[str, Any]:
    """Persist every Meta-Controller candidate decision, including vetoed ones."""
    meta = analysis.get("meta_governance") or {}
    decisions = meta.get("decisions") if isinstance(meta, dict) else []
    if not isinstance(decisions, list):
        decisions = []
    now = int(time.time() * 1000)
    con = _connect(path)
    recorded = 0
    blocked_recorded = 0
    try:
        for index, decision in enumerate(decisions):
            if not isinstance(decision, dict):
                continue
            symbol = str(decision.get("symbol") or "UNKNOWN")
            decision_state = str(decision.get("decision") or "REVIEW").upper()
            event_type = ("VETOED" if decision_state in ("VETOED", "REJECTED")
                          else "META_WATCHLIST" if decision_state == "WATCHLIST"
                          else "META_REVIEW" if decision_state == "REVIEW"
                          else "META_ACCEPTED")
            identity = "|".join((str(signature), symbol, str(decision.get("candidate_index", index)),
                                 str(decision.get("motor_id")), str(decision.get("direction")),
                                 str(decision.get("entry")), event_type))
            event_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
            exists = con.execute("SELECT 1 FROM signal_events WHERE id=?", (event_id,)).fetchone()
            if exists:
                continue
            reasons = decision.get("reason_codes") or []
            message = ("سیگنال توسط کنترل قطعی رد شد: " if event_type == "VETOED"
                       else "سیگنال فقط در واچ‌لیست نگه داشته شد: " if event_type == "META_WATCHLIST"
                       else "سیگنال نیازمند بازبینی است: " if event_type == "META_REVIEW"
                       else "تصمیم متا: سیگنال از کنترل سلامت عبور کرد.")
            con.execute(
                """INSERT INTO signal_events
                (id,created_ms,symbol,signal_id,event_type,previous_direction,
                 proposed_direction,price,message,details_json)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (event_id, now, symbol, None, event_type, None,
                 decision.get("direction"), decision.get("entry"),
                 message + "، ".join(str(x) for x in reasons),
                 json.dumps(decision, ensure_ascii=False))
            )
            recorded += 1
        # Preserve engine-level WAIT/BLOCK reasons even when no directional
        # candidate reached the Meta-Controller. These are diagnostics, not trades.
        for symbol, item in (analysis.get("symbols") or {}).items():
            if not isinstance(item, dict):
                continue
            reasons = item.get("blocked_reasons") or []
            if isinstance(reasons, str):
                reasons = [reasons]
            for index, reason in enumerate(reasons):
                identity = "|".join((str(signature), str(symbol), "ENGINE_BLOCKED",
                                     str(index), str(reason)))
                event_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
                exists = con.execute("SELECT 1 FROM signal_events WHERE id=?", (event_id,)).fetchone()
                if exists:
                    continue
                details = {"symbol": symbol, "motor_id": "CORE-ENGINE",
                           "decision": "WAIT", "reason_codes": [str(reason)],
                           "candidate_available": False}
                con.execute(
                    """INSERT INTO signal_events
                    (id,created_ms,symbol,signal_id,event_type,previous_direction,
                     proposed_direction,price,message,details_json)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (event_id, now, str(symbol), None, "ENGINE_BLOCKED", None,
                     None, None, "موتور پایه سیگنال صادر نکرد: " + str(reason),
                     json.dumps(details, ensure_ascii=False))
                )
                blocked_recorded += 1
        con.commit()
    finally:
        con.close()
    return {"recorded": recorded, "candidate_count": len(decisions),
            "vetoed": sum(1 for x in decisions if isinstance(x, dict) and x.get("decision") in ("VETOED", "REJECTED")),
            "watchlist": sum(1 for x in decisions if isinstance(x, dict) and x.get("decision") == "WATCHLIST"),
            "engine_blocked_recorded": blocked_recorded,
            "execution_enabled": False}
