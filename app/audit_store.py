"""Small durable SQLite audit log for scans and distinct signal events.

This stores analysis output only. It has no broker/order tables or execution code.
"""
from __future__ import annotations
import hashlib
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "fx_app_history.sqlite3"


def _connect() -> sqlite3.Connection:
    path = Path(os.environ.get("FX_APP_DB_PATH", str(DEFAULT_DB)))
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def initialize() -> None:
    with _connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            generated_at_ms INTEGER NOT NULL,
            recorded_at TEXT NOT NULL,
            strategy_version TEXT NOT NULL,
            signals INTEGER NOT NULL,
            waiting INTEGER NOT NULL,
            payload_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS signal_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_key TEXT NOT NULL UNIQUE,
            symbol TEXT NOT NULL,
            mode TEXT NOT NULL,
            side TEXT NOT NULL,
            score INTEGER,
            entry REAL,
            stop_loss REAL,
            recorded_at TEXT NOT NULL,
            payload_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_signal_events_recorded ON signal_events(recorded_at);
        CREATE INDEX IF NOT EXISTS idx_scans_recorded ON scans(recorded_at);
        CREATE TABLE IF NOT EXISTS daily_signal_audits (
            audit_date TEXT PRIMARY KEY,
            generated_at TEXT NOT NULL,
            report_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS signal_lifecycle (
            event_key TEXT PRIMARY KEY REFERENCES signal_events(event_key) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'WAITING_ENTRY',
            state_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_signal_lifecycle_status ON signal_lifecycle(status);
        INSERT OR IGNORE INTO signal_lifecycle(event_key,status,state_json,updated_at)
        SELECT event_key,'WAITING_ENTRY','{"status":"WAITING_ENTRY","target_hits":[],"risk_alert":null}',recorded_at
        FROM signal_events;
        """)


def _signal_key(symbol: str, mode: str, item: dict[str, Any]) -> str:
    # Stable identity is the closed execution-timeframe candle, not moving
    # quote/entry/SL values seen during each one-minute rescan.
    signal_id = item.get("signal_id")
    if isinstance(signal_id, str) and signal_id.strip():
        return hashlib.sha256(signal_id.strip().encode("utf-8")).hexdigest()
    material = {
        "symbol": symbol, "mode": mode, "side": item.get("side"),
        "entry": item.get("entry"), "stop_loss": item.get("stop_loss"),
        "targets": item.get("take_profits"),
    }
    raw = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def record_scan(result: dict[str, Any], recorded_at: str) -> dict[str, int]:
    initialize()
    summary = result.get("summary") or {}
    inserted_signals = 0
    with _connect() as con:
        con.execute(
            "INSERT INTO scans(generated_at_ms,recorded_at,strategy_version,signals,waiting,payload_json) VALUES(?,?,?,?,?,?)",
            (int(result.get("generated_at_ms", 0)), recorded_at, str(result.get("strategy_version") or "signal-engine-v2.1"),
             int(summary.get("signals", 0)), int(summary.get("waiting", 0)),
             json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        )
        for symbol, modes in (result.get("symbols") or {}).items():
            for mode, item in (modes or {}).items():
                if item.get("status") != "SIGNAL":
                    continue
                key = _signal_key(symbol, mode, item)
                cur = con.execute(
                    "INSERT OR IGNORE INTO signal_events(event_key,symbol,mode,side,score,entry,stop_loss,recorded_at,payload_json) VALUES(?,?,?,?,?,?,?,?,?)",
                    (key, symbol, mode, str(item.get("side", "")), item.get("score"),
                     item.get("entry"), item.get("stop_loss"), recorded_at,
                     json.dumps(item, ensure_ascii=False, separators=(",", ":")))
                )
                inserted_signals += cur.rowcount
                if cur.rowcount:
                    con.execute(
                        "INSERT OR IGNORE INTO signal_lifecycle(event_key,status,state_json,updated_at) VALUES(?,?,?,?)",
                        (key, "WAITING_ENTRY",
                         json.dumps({"status": "WAITING_ENTRY", "target_hits": [], "risk_alert": None},
                                    ensure_ascii=False, separators=(",", ":")), recorded_at)
                    )
    return {"scan_saved": 1, "new_signal_events": inserted_signals}


def get_signal_history(limit: int = 200) -> dict[str, Any]:
    initialize()
    limit = max(1, min(int(limit), 500))
    with _connect() as con:
        rows = con.execute(
            "SELECT e.id AS signal_number,e.event_key,e.symbol,e.mode,e.side,e.score,e.entry,e.stop_loss,e.recorded_at,e.payload_json,"
            "l.status AS lifecycle_status,l.state_json AS lifecycle_json "
            "FROM signal_events e LEFT JOIN signal_lifecycle l ON l.event_key=e.event_key "
            "ORDER BY e.id DESC LIMIT ?", (limit,)
        ).fetchall()
    items = []
    for row in rows:
        lifecycle = json.loads(row["lifecycle_json"] or "{}")
        items.append({"signal_number": row["signal_number"], "event_key": row["event_key"], "symbol": row["symbol"], "mode": row["mode"], "side": row["side"],
                      "score": row["score"], "entry": row["entry"], "stop_loss": row["stop_loss"],
                      "recorded_at": row["recorded_at"], "result": json.loads(row["payload_json"]),
                      "lifecycle": lifecycle or {"status": row["lifecycle_status"] or "UNTRACKED"}})
    return {"items": items, "count": len(items), "persistent": True}


def get_scan_history(limit: int = 100) -> dict[str, Any]:
    initialize()
    limit = max(1, min(int(limit), 500))
    with _connect() as con:
        rows = con.execute(
            "SELECT id,generated_at_ms,recorded_at,strategy_version,signals,waiting FROM scans ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()
    return {"items": [dict(r) for r in rows], "count": len(rows), "persistent": True}


def get_daily_signal_audit() -> dict[str, Any]:
    """Build a daily structural QA report; it does not claim to verify market outcomes."""
    from datetime import datetime, timezone

    initialize()
    now = datetime.now(timezone.utc)
    audit_date = now.date().isoformat()
    day_start = datetime.combine(now.date(), datetime.min.time(), tzinfo=timezone.utc).isoformat()
    with _connect() as con:
        rows = con.execute(
            "SELECT symbol,mode,side,score,entry,stop_loss,recorded_at,payload_json "
            "FROM signal_events WHERE recorded_at>=? ORDER BY id DESC", (day_start,)
        ).fetchall()

    findings: list[dict[str, Any]] = []
    reviewed: list[dict[str, Any]] = []
    for row in rows:
        payload = json.loads(row["payload_json"] or "{}")
        symbol, mode, side = row["symbol"], row["mode"], row["side"].upper()
        entry, stop = row["entry"], row["stop_loss"]
        targets = payload.get("take_profits") or payload.get("targets") or []
        problems: list[str] = []
        if side not in ("BUY", "SELL"):
            problems.append("جهت سیگنال نامعتبر است")
        if entry is None or stop is None:
            problems.append("قیمت ورود یا حد ضرر ثبت نشده است")
        elif side == "BUY" and float(stop) >= float(entry):
            problems.append("حد ضرر خرید باید پایین‌تر از ورود باشد")
        elif side == "SELL" and float(stop) <= float(entry):
            problems.append("حد ضرر فروش باید بالاتر از ورود باشد")
        if not targets:
            problems.append("هدف قیمتی ثبت نشده است")
        else:
            try:
                first_target = float(targets[0])
                if entry is not None and ((side == "BUY" and first_target <= float(entry)) or
                                          (side == "SELL" and first_target >= float(entry))):
                    problems.append("جهت هدف اول با جهت سیگنال سازگار نیست")
                if entry is not None and stop is not None:
                    risk = abs(float(entry) - float(stop))
                    reward = abs(first_target - float(entry))
                    if risk > 0 and reward / risk < 1.0:
                        problems.append("نسبت سود به زیان هدف اول کمتر از ۱ است")
            except (TypeError, ValueError, IndexError):
                problems.append("مقدار هدف قیمتی نامعتبر است")
        try:
            score = int(row["score"]) if row["score"] is not None else None
            if score is not None and not 0 <= score <= 100:
                problems.append("امتیاز سیگنال خارج از بازه ۰ تا ۱۰۰ است")
        except (TypeError, ValueError):
            problems.append("امتیاز سیگنال نامعتبر است")
        item = {"symbol": symbol, "mode": mode, "side": side,
                "score": row["score"], "recorded_at": row["recorded_at"],
                "problems": problems}
        reviewed.append(item)
        for problem in problems:
            findings.append({**item, "problem": problem})

    report = {
        "audit_date_utc": audit_date,
        "generated_at": now.isoformat(),
        "reviewed_signals": len(reviewed),
        "signals_with_findings": sum(1 for x in reviewed if x["problems"]),
        "finding_count": len(findings),
        "findings": findings,
        "signals": reviewed,
        "status": "FINDINGS" if findings else ("NO_SIGNALS" if not reviewed else "STRUCTURE_OK"),
        "scope": "بررسی ساختار سیگنال‌ها: ورود، حد ضرر، هدف، جهت و نسبت سود به زیان.",
        "limitation": "این گزارش به‌تنهایی برد یا باخت واقعی سیگنال را اثبات نمی‌کند؛ برای سنجش نتیجه بازار باید داده قیمت پس از صدور سیگنال نیز ذخیره و تطبیق داده شود.",
        "share_instruction": "گزارش را کپی و در گفت‌وگو با دستیار ارسال کنید تا ایرادها بررسی و اصلاح شوند."
    }
    encoded = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    with _connect() as con:
        con.execute(
            "INSERT INTO daily_signal_audits(audit_date,generated_at,report_json) VALUES(?,?,?) "
            "ON CONFLICT(audit_date) DO UPDATE SET generated_at=excluded.generated_at, report_json=excluded.report_json",
            (audit_date, now.isoformat(), encoded)
        )
    return report


def _rsi(values: list[float], period: int = 14) -> float | None:
    if len(values) <= period:
        return None
    gains = [max(0.0, values[i] - values[i-1]) for i in range(1, len(values))]
    losses = [max(0.0, values[i-1] - values[i]) for i in range(1, len(values))]
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss <= 1e-12:
        return 100.0 if avg_gain > 0 else 50.0
    return 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))


def _ema(values: list[float], period: int = 20) -> float | None:
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1)
    value = sum(values[:period]) / period
    for price in values[period:]:
        value = alpha * price + (1.0 - alpha) * value
    return value


def _risk_review(signal: dict[str, Any], symbol: str, symbol_bars: dict[str, Any],
                 age_minutes: float, scan_result: dict[str, Any]) -> dict[str, Any] | None:
    mode = str(signal.get("mode") or "").upper()
    if mode not in {"SWING", "MULTI_DAY"}:
        return None
    min_age = 180.0 if mode == "SWING" else 360.0
    if age_minutes < min_age:
        return None
    side = str(signal.get("side") or "").upper()
    checks = []
    for tf in ("H1", "H4", "D1"):
        rows = symbol_bars.get(tf)
        if not isinstance(rows, list) or len(rows) < 22:
            continue
        try:
            closes = [float(x["close"]) for x in rows[-40:]]
            last, prev = rows[-1], rows[-2]
            ema20 = _ema(closes, 20)
            rsi = _rsi(closes, 14)
            if ema20 is None:
                continue
            below = float(last["close"]) < ema20
            above = float(last["close"]) > ema20
            bearish_pair = float(last["close"]) < float(last["open"]) and float(prev["close"]) < float(prev["open"])
            bullish_pair = float(last["close"]) > float(last["open"]) and float(prev["close"]) > float(prev["open"])
            if side == "BUY":
                checks.append({"tf": tf, "saturated": rsi is not None and rsi >= 70,
                               "reversal": below or bearish_pair, "rsi": rsi})
            elif side == "SELL":
                checks.append({"tf": tf, "saturated": rsi is not None and rsi <= 30,
                               "reversal": above or bullish_pair, "rsi": rsi})
        except (KeyError, TypeError, ValueError):
            continue
    saturated = [x for x in checks if x["saturated"] and x["tf"] in ("H4", "D1")]
    reversals = [x for x in checks if x["reversal"]]
    forecast_root = scan_result.get("research_forecasts") or {}
    symbol_result = (scan_result.get("symbols") or {}).get(symbol) or {}
    symbol_forecasts = symbol_result.get("research_forecasts") if isinstance(symbol_result, dict) else {}
    symbol_forecasts = symbol_forecasts if isinstance(symbol_forecasts, dict) else {}
    forecast = ((forecast_root.get("predictive_ai_by_symbol") or {}).get(symbol)
                or forecast_root.get(symbol) or forecast_root.get("predictive_ai") or
                symbol_forecasts.get("predictive_ai") or {})
    forecast_risk = forecast.get("reversal_risk_pct")
    try:
        forecast_risk = float(forecast_risk) if forecast_risk is not None else None
    except (TypeError, ValueError):
        forecast_risk = None
    risk_score = int(bool(saturated)) + int(len(reversals) >= 2) + int(forecast_risk is not None and forecast_risk >= 70)
    if risk_score < 2 and not (forecast_risk is not None and forecast_risk >= 85):
        return None
    return {
        "type": "POSITION_REVERSAL_RISK",
        "severity": "HIGH" if risk_score >= 3 else "ELEVATED",
        "risk_score": risk_score,
        "title": "هشدار خطر برگشت سیگنال",
        "message": "اشباع یا نشانه‌های برگشت در تایم‌فریم‌های بالاتر دیده شده است؛ وضعیت سیگنال را فوراً بررسی کن و در صورت تأیید، بستن دستی را در نظر بگیر.",
        "timeframes": [x["tf"] for x in reversals],
        "saturation_timeframes": [x["tf"] for x in saturated],
        "rsi": {x["tf"]: round(x["rsi"], 1) for x in checks if x["rsi"] is not None},
        "predictive_ai_reversal_risk_pct": forecast_risk,
        "generated_at_ms": int(__import__("time").time() * 1000),
        "execution_enabled": False,
    }


def review_signal_outcomes(snapshot: dict[str, Any] | None,
                           scan_result: dict[str, Any] | None = None,
                           now_ms: int | None = None) -> dict[str, Any]:
    """Resolve signal outcomes against post-signal OHLC; advisory only, never places/closes trades."""
    import time
    from datetime import datetime, timezone
    initialize()
    now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    scan_result = scan_result if isinstance(scan_result, dict) else {}
    bars_root = snapshot.get("bars", {}) if isinstance(snapshot, dict) else {}
    quotes = snapshot.get("quotes", {}) if isinstance(snapshot, dict) else {}
    reviewed = 0
    changed = 0
    alerts: list[dict[str, Any]] = []
    with _connect() as con:
        rows = con.execute(
            "SELECT e.event_key,e.symbol,e.mode,e.side,e.entry,e.stop_loss,e.recorded_at,e.payload_json,"
            "l.status,l.state_json FROM signal_events e JOIN signal_lifecycle l ON l.event_key=e.event_key "
            "WHERE l.status NOT IN ('TP3_HIT','STOP_LOSS','STOP_AFTER_TP1','STOP_AFTER_TP2','EXPIRED','REVERSAL_EXIT') ORDER BY e.id ASC"
        ).fetchall()
        for row in rows:
            reviewed += 1
            payload = json.loads(row["payload_json"] or "{}")
            state = json.loads(row["state_json"] or "{}")
            mode, symbol, side = str(row["mode"]).upper(), row["symbol"], str(row["side"]).upper()
            tf = {"SCALP": "M5", "SWING": "H1", "MULTI_DAY": "H4", "REVERSAL": "M15"}.get(mode, "H1")
            symbol_bars = bars_root.get(symbol, {}) if isinstance(bars_root, dict) else {}
            candles = symbol_bars.get(tf, []) if isinstance(symbol_bars, dict) else []
            try:
                entry, stop = float(row["entry"]), float(row["stop_loss"])
                targets = [float(x) for x in (payload.get("take_profits") or payload.get("targets") or [])[:3]]
                recorded_ms = int(datetime.fromisoformat(row["recorded_at"].replace("Z", "+00:00")).timestamp() * 1000)
                signal_ts = int(payload.get("signal_candle_ts_ms") or payload.get("signal_ts_ms") or recorded_ms)
            except (TypeError, ValueError):
                continue
            target_hits = list(state.get("target_hits") or [])
            stored_status = str(state.get("status") or row["status"] or "WAITING_ENTRY")
            status = (str(state.get("pre_warning_status") or "ACTIVE")
                      if stored_status == "REVERSAL_WARNING" else stored_status)
            last_checked = int(state.get("last_checked_ms") or signal_ts)
            for candle in candles if isinstance(candles, list) else []:
                try:
                    ts = int(candle.get("ts"))
                    if ts <= max(signal_ts, last_checked):
                        continue
                    if candle.get("complete") is False:
                        continue
                    high, low = float(candle["high"]), float(candle["low"])
                    if low <= 0 or high < low:
                        continue
                    if "open" in candle and "close" in candle:
                        candle_open, candle_close = float(candle["open"]), float(candle["close"])
                        if candle_open <= 0 or candle_close <= 0 or high < max(candle_open, candle_close) or low > min(candle_open, candle_close):
                            continue
                except (TypeError, ValueError, KeyError, OverflowError):
                    continue
                last_checked = max(last_checked, ts)
                entry_touched = low <= entry <= high
                if status == "WAITING_ENTRY":
                    if not entry_touched:
                        continue
                    status = "ACTIVE"
                    state["entry_confirmed_at_ms"] = ts
                stop_touched = low <= stop if side == "BUY" else high >= stop
                pending_targets = [(i, t) for i, t in enumerate(targets, 1) if i not in target_hits]
                target_touched = [(i, t) for i, t in pending_targets
                                  if (high >= t if side == "BUY" else low <= t)]
                if stop_touched and target_touched:
                    status = "STOP_LOSS" if not target_hits else "STOP_AFTER_TP" + str(max(target_hits))
                    state["stop_hit_at_ms"] = ts
                    state["ambiguous_candle_resolved"] = "conservative_stop_first"
                    break
                if stop_touched:
                    status = "STOP_LOSS" if not target_hits else "STOP_AFTER_TP" + str(max(target_hits))
                    state["stop_hit_at_ms"] = ts
                    break
                for index, _ in target_touched:
                    target_hits.append(index)
                    state.setdefault("target_hit_times_ms", {})[str(index)] = ts
                target_hits = sorted(set(target_hits))
                if len(target_hits) >= 3:
                    status = "TP3_HIT"
                    break
                elif len(target_hits) >= 2:
                    status = "TP2_HIT"
                elif len(target_hits) >= 1:
                    status = "TP1_HIT"
            # Attach a quote-side mark and clearly labelled analytical P/L.
            # BUY exits are marked at bid; SELL exits are marked at ask.
            quote = quotes.get(symbol, {}) if isinstance(quotes, dict) else {}
            try:
                bid, ask = float(quote["bid"]), float(quote["ask"])
                quote_ts = int(quote["ts"])
                quote_age = max(0.0, (now_ms - quote_ts) / 1000.0)
                if 0 < bid < ask and quote_age <= 90:
                    mark = bid if side == "BUY" else ask
                    pip = 0.01 if symbol.endswith("JPY") else 0.0001
                    floating_pips = ((mark - entry) if side == "BUY" else (entry - mark)) / pip
                    state["last_price"] = mark
                    state["last_price_at_ms"] = quote_ts
                    state["last_price_age_seconds"] = round(quote_age, 1)
                    state["last_price_status"] = "FRESH"
                    if status in {"ACTIVE", "TP1_HIT", "TP2_HIT", "REVERSAL_WARNING"}:
                        state["floating_pnl_pips_estimate"] = round(floating_pips, 1)
                    else:
                        state["floating_pnl_pips_estimate"] = None
                else:
                    state["last_price_status"] = "STALE_OR_INVALID"
                    state["floating_pnl_pips_estimate"] = None
            except (KeyError, TypeError, ValueError, OverflowError):
                state["last_price_status"] = "UNAVAILABLE"
                state["floating_pnl_pips_estimate"] = None
            if status in {"STOP_LOSS", "TP3_HIT"}:
                exit_level = stop if status == "STOP_LOSS" else (targets[2] if len(targets) >= 3 else None)
                if exit_level is not None:
                    pip = 0.01 if symbol.endswith("JPY") else 0.0001
                    state["estimated_terminal_pnl_pips"] = round(
                        ((float(exit_level) - entry) if side == "BUY" else (entry - float(exit_level))) / pip, 1)
            state["status"] = status
            state["target_hits"] = target_hits
            state["last_checked_ms"] = last_checked
            state["last_checked_at"] = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).isoformat()
            q = quotes.get(symbol, {}) if isinstance(quotes, dict) else {}
            try:
                state["last_price"] = float(q.get("bid" if side == "BUY" else "ask"))
            except (TypeError, ValueError, AttributeError):
                state["last_price"] = None
            age_minutes = max(0.0, (now_ms - recorded_ms) / 60000)
            expiry_minutes = {"SCALP": 15, "SWING": 7 * 24 * 60, "MULTI_DAY": 21 * 24 * 60, "REVERSAL": 24 * 60}.get(mode, 7 * 24 * 60)
            has_post_signal_market_candle = last_checked > signal_ts
            if has_post_signal_market_candle and status == "WAITING_ENTRY" and age_minutes > expiry_minutes:
                status = "EXPIRED"
                state["terminal_reason"] = "در بازه اعتبار سیگنال، نقطه ورود لمس نشد."
            elif has_post_signal_market_candle and status in {"ACTIVE", "TP1_HIT", "TP2_HIT"} and age_minutes > expiry_minutes:
                status = "EXPIRED"
                state["terminal_reason"] = "افق زمانی سیگنال پایان یافت؛ نتیجه با قیمت بازار بسته نشد."
            risk = (_risk_review({"mode": mode, "side": side}, symbol, symbol_bars if isinstance(symbol_bars, dict) else {}, age_minutes, scan_result)
                    if status not in {"WAITING_ENTRY", "EXPIRED", "STOP_LOSS", "STOP_AFTER_TP1", "STOP_AFTER_TP2", "TP3_HIT"} else None)
            old_alert = state.get("risk_alert")
            terminal_statuses = {"STOP_LOSS", "STOP_AFTER_TP1", "STOP_AFTER_TP2", "EXPIRED", "TP3_HIT", "REVERSAL_EXIT"}
            if risk and status not in terminal_statuses:
                if not old_alert:
                    state["pre_warning_status"] = status
                    alerts.append({"event_key": row["event_key"], "symbol": symbol, "mode": mode,
                                   "side": side, **risk})
                state["risk_alert"] = risk
                status = "REVERSAL_WARNING"
                state["reversal_warning_at_ms"] = state.get("reversal_warning_at_ms") or risk["generated_at_ms"]
                state["terminal_reason"] = "هشدار چندعاملی برگشت روند صادر شد؛ اعتبار سیگنال متوقف و بررسی فوری بستن دستی توصیه می‌شود. هیچ معامله‌ای خودکار بسته نشده است."
            elif not risk and old_alert and status not in terminal_statuses:
                state["risk_alert"] = None
                status = state.pop("pre_warning_status", "ACTIVE")
                state.pop("reversal_warning_at_ms", None)
                state["terminal_reason"] = None
            if status in {"STOP_LOSS", "STOP_AFTER_TP1", "STOP_AFTER_TP2", "TP3_HIT", "EXPIRED"}:
                state["risk_alert"] = None
                state.pop("pre_warning_status", None)
                state.pop("reversal_warning_at_ms", None)
            if status in {"STOP_LOSS", "STOP_AFTER_TP1", "STOP_AFTER_TP2"}:
                state["terminal_reason"] = "حد ضرر لمس شده است؛ این رکورد نتیجه تحلیلی است، نه اجرای بروکر."
            elif status == "TP3_HIT":
                state["terminal_reason"] = "هر سه هدف قیمتی لمس شده‌اند؛ نتیجه با داده OHLC ثبت شده است."
            state["status"] = status
            encoded = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
            con.execute("UPDATE signal_lifecycle SET status=?,state_json=?,updated_at=? WHERE event_key=?",
                        (status, encoded, datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).isoformat(), row["event_key"]))
            changed += 1
    return {"reviewed": reviewed, "updated": changed, "alerts": alerts,
            "execution_enabled": False,
            "method": "OHLC post-signal candle audit; conservative stop-first when SL and target occur in the same candle."}
