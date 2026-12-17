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
    con.execute("""CREATE TABLE IF NOT EXISTS schema_migrations(
      version TEXT PRIMARY KEY, applied_ms INTEGER NOT NULL)""")
    migration_done = con.execute(
        "SELECT 1 FROM schema_migrations WHERE version=?", ("directional_stop_loss_v1",)
    ).fetchone()
    if not migration_done:
        # A historical SL outcome based on an inverted stop is quarantined, not counted as a loss.
        legacy_rows = con.execute(
            "SELECT id,symbol,direction,entry,stop_loss,status,raw_json FROM signals WHERE stop_loss IS NOT NULL"
        ).fetchall()
        for legacy in legacy_rows:
            if _stop_is_directionally_valid(legacy["direction"], legacy["entry"], legacy["stop_loss"]):
                continue
            repaired = _repair_stop_loss(legacy["direction"], legacy["entry"], legacy["stop_loss"], legacy["symbol"])
            if repaired is None:
                continue
            try:
                legacy_raw = json.loads(legacy["raw_json"] or "{}")
            except (TypeError, ValueError):
                legacy_raw = {}
            legacy_raw["stop_loss_original"] = legacy["stop_loss"]
            legacy_raw["stop_loss_repaired"] = True
            status = legacy["status"]
            reason = None
            if status == "SL":
                legacy_raw["previous_status"] = "SL"
                status = "INVALID_SL_QUARANTINED"
                reason = "نتیجهٔ حد ضرر قبلی به‌دلیل قرارگیری حد ضرر در سمت اشتباه ورود قرنطینه شد؛ زیان معتبر محسوب نمی‌شود."
            con.execute(
                "UPDATE signals SET stop_loss=?,status=?,reason=COALESCE(?,reason),raw_json=? WHERE id=?",
                (repaired, status, reason, json.dumps(legacy_raw, ensure_ascii=False), legacy["id"])
            )
    
        con.execute("INSERT INTO schema_migrations(version,applied_ms) VALUES(?,?)",
                    ("directional_stop_loss_v1", int(time.time() * 1000)))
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

def _stop_is_directionally_valid(direction: str, entry: float, stop: Any) -> bool:
    value = _finite_price(stop)
    side = str(direction).upper()
    if side not in ("BUY", "SELL") or value is None or not math.isfinite(float(entry)) or float(entry) <= 0:
        return False
    return value < float(entry) if side == "BUY" else value > float(entry)


def _repair_stop_loss(direction: str, entry: float, stop: Any, symbol: str | None = None) -> float | None:
    """Repair only an inverted SL by mirroring its distance around entry.

    Signal direction, entry and take-profit levels are intentionally untouched.
    Missing/zero-distance stops are not guessed.
    """
    value = _finite_price(stop)
    entry_value = _finite_price(entry)
    if entry_value is None or value is None:
        return None
    side = str(direction).upper()
    if side not in ("BUY", "SELL"):
        return None
    if _stop_is_directionally_valid(side, entry_value, value):
        return value
    distance = abs(entry_value - value)
    if distance <= max(entry_value * 1e-10, 1e-12):
        return None
    repaired = entry_value - distance if side == "BUY" else entry_value + distance
    decimals = 3 if str(symbol or "").upper().endswith("JPY") else 5 if symbol else 8
    repaired = round(repaired, decimals)
    return repaired if _stop_is_directionally_valid(side, entry_value, repaired) else None



def _fallback_stop_loss(direction: str, entry: float, symbol: str, cycle: str,
                        snapshot: dict[str, Any]) -> float | None:
    """Build a protective fallback only from valid, supplied market candles.

    No price-distance guess is made when the required timeframe history is absent.
    """
    side = str(direction).upper()
    if side not in ("BUY", "SELL"):
        return None
    tf = "M15" if "SCALP" in str(cycle).upper() else "D1" if "MULTI_DAY" in str(cycle).upper() else "H1"
    by_tf = ((snapshot.get("bars") or {}).get(symbol) or {})
    candles = by_tf.get(tf) or []
    rows = []
    for candle in candles[-30:]:
        def value(key):
            raw = candle.get(key) if isinstance(candle, dict) else getattr(candle, key, None)
            return _finite_price(raw)
        high, low, close = value("high"), value("low"), value("close")
        if high is None or low is None or close is None or high < low:
            continue
        rows.append((high, low, close))
    if len(rows) < 15:
        return None
    true_ranges = []
    previous_close = None
    for high, low, close in rows:
        tr = high - low if previous_close is None else max(
            high - low, abs(high - previous_close), abs(low - previous_close)
        )
        if tr > 0 and math.isfinite(tr):
            true_ranges.append(tr)
        previous_close = close
    if len(true_ranges) < 14:
        return None
    atr_value = sum(true_ranges[-14:]) / 14.0
    if not math.isfinite(atr_value) or atr_value <= 0:
        return None
    recent = rows[-20:]
    if side == "BUY":
        structural = max(0.0, entry - min(low for _, low, _ in recent) + 0.10 * atr_value)
    else:
        structural = max(0.0, max(high for high, _, _ in recent) - entry + 0.10 * atr_value)
    distance = max(1.5 * atr_value, structural)
    if "MULTI_DAY" in str(cycle).upper():
        distance = min(distance, 1.75 * atr_value)
    decimals = 3 if str(symbol).upper().endswith("JPY") else 5
    tick = 10 ** (-decimals)
    distance = max(distance, tick)
    stop = entry - distance if side == "BUY" else entry + distance
    stop = round(stop, decimals)
    return stop if _stop_is_directionally_valid(side, entry, stop) else None


def _crossed(direction: str, price: float, level: float, is_stop: bool) -> bool:
    if direction == "BUY":
        return price <= level if is_stop else price >= level
    return price >= level if is_stop else price <= level

def update_signal_history(analysis: dict[str, Any], snapshot: dict[str, Any],
                          path: str | None = None) -> dict[str, Any]:
    now = int(time.time() * 1000)
    con = _connect(path)
    created = []
    transitions = []
    reversal_alerts = []
    exit_events = []
    try:
        # First resolve currently open records using the latest executable quote side.
        rows = con.execute("SELECT * FROM signals WHERE status IN ('OPEN','TP1','TP2')").fetchall()
        for row in rows:
            targets = json.loads(row["take_profits_json"])
            target_index = int(row["current_target"])
            stop = _repair_stop_loss(row["direction"], row["entry"], row["stop_loss"], row["symbol"])
            status = row["status"]
            new_status = status
            reason = None
            raw = json.loads(row["raw_json"])
            if stop is None:
                # Try a candle-derived protective stop before quarantining the active signal.
                fallback = _fallback_stop_loss(
                    row["direction"], float(row["entry"]), row["symbol"], row["cycle"], snapshot
                )
                if fallback is not None:
                    stop = fallback
                    raw["stop_loss_original"] = row["stop_loss"]
                    raw["stop_loss"] = fallback
                    raw["stop_loss_repaired"] = True
                    raw["stop_loss_repair_method"] = "TIMEFRAME_ATR_STRUCTURAL_FALLBACK"
                else:
                    # No valid stop can be invented without adequate timeframe candles.
                    raw["stop_loss_invalid"] = True
                    con.execute(
                        "UPDATE signals SET status=?,stop_loss=NULL,updated_ms=?,reason=? WHERE id=?",
                        ("INVALID_SL_QUARANTINED", now,
                         "حد ضرر معتبر نیست و تاریخچه کافی برای محاسبه جایگزین وجود ندارد؛ سیگنال قرنطینه شد.",
                         row["id"])
                    )
                    transitions.append({"id": row["id"], "symbol": row["symbol"],
                                        "direction": row["direction"],
                                        "status": "INVALID_SL_QUARANTINED",
                                        "price": None, "reason": "INVALID_DIRECTIONAL_STOP_LOSS_NO_CANDLE_FALLBACK",
                                        "updated_ms": now})
                    continue
            ttl = max(1, int(raw.get("expires_minutes") or 1440))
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
            # Exit Committee may tighten an SL, but it may never move it across entry.
            current_valid_stop = _repair_stop_loss(row["direction"], row["entry"], stop, row["symbol"])
            if (proposed_stop is not None
                    and _stop_is_directionally_valid(row["direction"], row["entry"], proposed_stop)
                    and (current_valid_stop is None
                         or (proposed_stop > current_valid_stop if row["direction"] == "BUY"
                             else proposed_stop < current_valid_stop))):
                stop = proposed_stop
            raw["exit_committee"] = exit_committee
            raw["stop_loss_repaired"] = bool(
                row["stop_loss"] is not None and stop is not None
                and abs(float(row["stop_loss"]) - float(stop)) > 1e-12
                and not _stop_is_directionally_valid(row["direction"], row["entry"], row["stop_loss"])
            )
            con.execute("UPDATE signals SET stop_loss=?,raw_json=?,updated_ms=? WHERE id=?",
                        (stop, json.dumps(raw, ensure_ascii=False), now, row["id"]))
            changed = (prior_exit.get("action") != exit_committee.get("action")
                       or (proposed_stop is not None and
                           (row["stop_loss"] is None or abs(proposed_stop - float(row["stop_loss"])) > 1e-10)))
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
            # EXIT_NOW closes the ELIA QUANT virtual signal record at the latest
            # executable-side quote. This is not a broker order or real-position close.
            price = _price(snapshot, row["symbol"], row["direction"])
            if exit_committee.get("action") == "EXIT_NOW" and price is not None:
                new_status, reason = "EXIT_BY_COMMITTEE", str(exit_committee.get("action_label_fa") or "خروج توسط کمیته خروج")
            elif now - int(row["created_ms"]) >= ttl * 60_000:
                new_status, reason = "EXPIRED", "اعتبار زمانی سیگنال پایان یافت"
            elif price is None:
                continue
            # Conservative ordering: a quote beyond SL is recorded as SL.
            # A single quote cannot prove the intraperiod order of SL/TP.
            elif stop is not None and _crossed(row["direction"], price, float(stop), True):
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
            if new_status != status:
                con.execute("UPDATE signals SET status=?,current_target=?,updated_ms=?,outcome_price=?,reason=? WHERE id=?",
                    (new_status, target_index, now, price, reason, row["id"]))
                transitions.append({"id": row["id"], "symbol": row["symbol"], "direction": row["direction"],
                                    "status": new_status, "price": price, "reason": reason, "updated_ms": now})
        # Insert only genuinely new engine-specific signals. Identical active setups are deduplicated.
        for symbol, item in (analysis.get("symbols") or {}).items():
            for sig in item.get("signals") or []:
                meta_state = str((sig.get("meta_decision") or {}).get("state") or "ACCEPTED").upper()
                if meta_state in ("WATCHLIST", "REJECTED", "VETOED"):
                    continue
                direction = str(sig.get("direction", "")).upper()
                if direction not in ("BUY", "SELL"):
                    continue
                try:
                    entry = float(sig["entry"])
                    targets = [float(x) for x in (sig.get("take_profits") or [])]
                    if entry <= 0 or not math.isfinite(entry) or not targets:
                        continue
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
                # A malformed SL field is treated like a missing stop and gets
                # the same candle-derived fallback instead of dropping the candidate.
                try:
                    raw_stop = float(sig["stop_loss"]) if sig.get("stop_loss") is not None else None
                except (TypeError, ValueError, OverflowError):
                    raw_stop = None
                stop = _repair_stop_loss(direction, entry, raw_stop, symbol)
                cycle = str(sig.get("cycle") or sig.get("engine") or "SCALP").upper()
                if stop is None:
                    stop = _fallback_stop_loss(direction, entry, symbol, cycle, snapshot)
                    if stop is None:
                        # Keep the candidate in analysis; do not fabricate a ledger stop.
                        sig["stop_loss_validation"] = "PENDING_VALID_CANDLE_HISTORY"
                        continue
                    sig["stop_loss_original"] = raw_stop
                    sig["stop_loss_repaired"] = True
                    sig["stop_loss_repair_method"] = "TIMEFRAME_ATR_STRUCTURAL_FALLBACK"
                    sig["stop_loss"] = stop
                elif raw_stop is not None and abs(stop - raw_stop) > 1e-12:
                    sig["stop_loss_original"] = raw_stop
                    sig["stop_loss"] = stop
                    sig["stop_loss_repaired"] = True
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
                fp = "|".join((symbol, cycle, engine, direction))
                existing = con.execute("SELECT id FROM signals WHERE fingerprint=? AND status IN ('OPEN','TP1','TP2')", (fp,)).fetchone()
                if existing:
                    continue
                cooldown = 15 if "SCALP" in cycle else 240 if "SWING" in cycle else 1440
                recent = con.execute("SELECT created_ms FROM signals WHERE fingerprint=? ORDER BY created_ms DESC LIMIT 1", (fp,)).fetchone()
                if recent and now - int(recent["created_ms"]) < cooldown * 60_000:
                    continue
                ident = str(uuid.uuid4())
                con.execute("""INSERT INTO signals(id,created_ms,updated_ms,symbol,cycle,engine,direction,entry,
                  stop_loss,take_profits_json,current_target,status,fingerprint,raw_json)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (ident, now, now, symbol, cycle, engine, direction, entry, stop,
                   json.dumps(targets), 0, "OPEN", fp, json.dumps(sig, ensure_ascii=False)))
                created.append({"id": ident, "symbol": symbol, "cycle": cycle, "engine": engine,
                                "direction": direction, "entry": entry, "stop_loss": stop,
                                "take_profits": targets, "status": "OPEN", "created_ms": now})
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
                           (int(since_ms), max(1, min(int(limit), 300)))).fetchall()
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
                "invalidated": 0, "expired": 0, "exit_by_committee": 0,
            })
            status = str(record["status"] or "").upper()
            target = int(record["current_target"] or 0)
            stats["total"] += 1
            stats["open"] += int(status in ("OPEN", "TP1", "TP2"))
            stats["tp1_reached"] += int(target >= 1)
            stats["tp2_reached"] += int(target >= 2)
            stats["tp3_completed"] += int(status == "TP3_DONE" or target >= 3)
            stats["stop_losses"] += int(status == "SL")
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
              "reason": r["reason"], "exit_committee": raw.get("exit_committee") or {}})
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
