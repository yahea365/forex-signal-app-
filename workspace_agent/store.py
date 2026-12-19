"""Durable SQLite journal for runs, source candles, engine results and reports."""
from __future__ import annotations
import json
import sqlite3
from contextlib import contextmanager
import time
from pathlib import Path
from typing import Any

class ResearchStore:
    def __init__(self, path: str):
        self.path=path
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        self._init()

    def _connect(self):
        db=sqlite3.connect(self.path,timeout=15)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @contextmanager
    def _connection(self):
        db = self._connect()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _init(self):
        with self._connection() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY AUTOINCREMENT, started_at_ms INTEGER NOT NULL, finished_at_ms INTEGER, status TEXT NOT NULL, details_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS candles(symbol TEXT NOT NULL,timeframe TEXT NOT NULL,ts INTEGER NOT NULL,source TEXT NOT NULL,ohlc_json TEXT NOT NULL,PRIMARY KEY(symbol,timeframe,ts));
            CREATE TABLE IF NOT EXISTS engine_results(id INTEGER PRIMARY KEY AUTOINCREMENT,run_id INTEGER NOT NULL REFERENCES runs(id),engine_id TEXT NOT NULL,symbol TEXT NOT NULL,horizon TEXT NOT NULL,status TEXT NOT NULL,evidence_state TEXT NOT NULL,result_json TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_engine_symbol ON engine_results(symbol,engine_id,id);
            CREATE TABLE IF NOT EXISTS backtests(id INTEGER PRIMARY KEY AUTOINCREMENT,run_id INTEGER NOT NULL REFERENCES runs(id),symbol TEXT NOT NULL,timeframe TEXT NOT NULL,result_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY AUTOINCREMENT,run_id INTEGER NOT NULL REFERENCES runs(id),created_at_ms INTEGER NOT NULL,delivery_status TEXT NOT NULL,message TEXT NOT NULL,report_digest TEXT);
            CREATE TABLE IF NOT EXISTS signal_delivery_outbox(
                signal_id TEXT PRIMARY KEY, created_at_ms INTEGER NOT NULL,
                payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING',
                attempts INTEGER NOT NULL DEFAULT 0, delivered_at_ms INTEGER, last_error TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_signal_outbox_pending
                ON signal_delivery_outbox(status, created_at_ms);
            CREATE TABLE IF NOT EXISTS protection_alert_outbox(
                event_id TEXT PRIMARY KEY, created_at_ms INTEGER NOT NULL,
                payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING',
                attempts INTEGER NOT NULL DEFAULT 0, delivered_at_ms INTEGER, last_error TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_protection_outbox_pending
                ON protection_alert_outbox(status, created_at_ms);
            CREATE TABLE IF NOT EXISTS signal_outcome_reviews(
                signal_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
                status TEXT NOT NULL, highest_target INTEGER NOT NULL DEFAULT 0,
                last_checked_bar_ts INTEGER NOT NULL DEFAULT 0,
                terminal INTEGER NOT NULL DEFAULT 0, review_json TEXT NOT NULL,
                updated_at_ms INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_signal_outcome_recent
                ON signal_outcome_reviews(updated_at_ms DESC);
            CREATE TABLE IF NOT EXISTS daily_audit_runs(
                audit_day TEXT PRIMARY KEY, status TEXT NOT NULL,
                run_id INTEGER, audit_json TEXT, started_at_ms INTEGER NOT NULL,
                completed_at_ms INTEGER
            );
            """)
            columns={row[1] for row in db.execute("PRAGMA table_info(reports)")}
            if "report_digest" not in columns:
                db.execute("ALTER TABLE reports ADD COLUMN report_digest TEXT")

    def start_run(self, details: dict) -> int:
        with self._connection() as db:
            cur=db.execute("INSERT INTO runs(started_at_ms,status,details_json) VALUES(?,?,?)",
                (int(time.time()*1000),"RUNNING",json.dumps(details,ensure_ascii=False)))
            return int(cur.lastrowid)

    def save_candles(self, symbol: str, timeframe: str, source: str, candles: list[dict]) -> None:
        with self._connection() as db:
            db.executemany("INSERT OR REPLACE INTO candles(symbol,timeframe,ts,source,ohlc_json) VALUES(?,?,?,?,?)",
                [(symbol,timeframe,int(c["ts"]),source,json.dumps(c,separators=(",",":"))) for c in candles])

    def save_engine_results(self, run_id: int, results: list[dict]) -> None:
        with self._connection() as db:
            db.executemany("INSERT INTO engine_results(run_id,engine_id,symbol,horizon,status,evidence_state,result_json) VALUES(?,?,?,?,?,?,?)",
                [(run_id,r["engine_id"],r["symbol"],r["horizon"],r["status"],r["evidence_state"],json.dumps(r,ensure_ascii=False,separators=(",",":"))) for r in results])

    def save_backtests(self, run_id: int, results: list[dict]) -> None:
        with self._connection() as db:
            db.executemany("INSERT INTO backtests(run_id,symbol,timeframe,result_json) VALUES(?,?,?,?)",
                [(run_id,r["symbol"],r["timeframe"],json.dumps(r,ensure_ascii=False,separators=(",",":"))) for r in results])

    def finish_run(self, run_id: int, status: str, details: dict) -> None:
        with self._connection() as db:
            db.execute("UPDATE runs SET finished_at_ms=?,status=?,details_json=? WHERE id=?",
                (int(time.time()*1000),status,json.dumps(details,ensure_ascii=False),run_id))

    def should_deliver_report(self, digest: str, min_interval_seconds: int=900, *, now_ms: int | None=None) -> bool:
        """Send only changed reports and enforce a minimum interval between Telegram messages."""
        now=int(time.time()*1000) if now_ms is None else int(now_ms)
        with self._connection() as db:
            last=db.execute(
                "SELECT report_digest,created_at_ms FROM reports WHERE delivery_status='sent' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if not last:
            return True
        last_digest,last_sent_at=last
        if last_digest and last_digest==digest:
            return False
        return now-int(last_sent_at) >= max(60,int(min_interval_seconds))*1000

    def save_report(self, run_id: int, status: str, message: str, digest: str | None=None) -> None:
        with self._connection() as db:
            db.execute("INSERT INTO reports(run_id,created_at_ms,delivery_status,message,report_digest) VALUES(?,?,?,?,?)",
                (run_id,int(time.time()*1000),status,message,digest))

    def enqueue_signal_cards(self, cards: list[dict]) -> int:
        """Persist each demo signal once; retry expired items if the same signal reappears."""
        now=int(time.time()*1000)
        rows=[]
        for card in cards or []:
            if not isinstance(card,dict):
                continue
            signal_id=str(card.get("signal_id") or "").strip()
            if not signal_id:
                continue
            try:
                created_at=int(card.get("created_ms"))
            except (TypeError,ValueError,OverflowError):
                continue
            if created_at <= 0 or created_at > now + 60_000 or now - created_at > 300_000:
                continue
            rows.append((signal_id,created_at,json.dumps(card,ensure_ascii=False,separators=(",",":"))))
        if not rows:
            return 0
        with self._connection() as db:
            before=db.total_changes
            db.executemany(
                """INSERT INTO signal_delivery_outbox(signal_id,created_at_ms,payload_json,status)
                   VALUES(?,?,?,'PENDING')
                   ON CONFLICT(signal_id) DO UPDATE SET
                     created_at_ms=excluded.created_at_ms,
                     payload_json=excluded.payload_json,
                     status='PENDING', attempts=0, last_error=NULL, delivered_at_ms=NULL
                   WHERE signal_delivery_outbox.status='EXPIRED'""",
                rows,
            )
            inserted = db.total_changes-before
            # New events and expired retries are queued; delivered/cancelled IDs stay deduplicated.
            db.executemany(
                "UPDATE signal_delivery_outbox SET created_at_ms=?,payload_json=? "
                "WHERE signal_id=? AND status='PENDING'",
                [(created_at, payload_json, signal_id)
                 for signal_id, created_at, payload_json in rows],
            )
            return inserted

    def reconcile_pending_signal_cards(self, active_signal_ids: list[str]) -> int:
        """Cancel queued alerts that are no longer present in the latest demo signal feed."""
        active = {str(value).strip() for value in (active_signal_ids or []) if str(value).strip()}
        with self._connection() as db:
            rows = db.execute(
                "SELECT signal_id FROM signal_delivery_outbox WHERE status='PENDING'"
            ).fetchall()
            stale = [row[0] for row in rows if row[0] not in active]
            if stale:
                db.executemany(
                    "UPDATE signal_delivery_outbox SET status='CANCELLED', "
                    "last_error='signal is no longer ACTIVE in latest core scan' WHERE signal_id=?",
                    [(value,) for value in stale],
                )
        return len(stale)

    def pending_signal_cards(self, limit: int=3) -> list[dict]:
        """Return a bounded oldest-first batch; failed sends remain pending for retry."""
        now=int(time.time()*1000)
        with self._connection() as db:
            db.execute(
                "UPDATE signal_delivery_outbox SET status='EXPIRED',last_error='signal expired before delivery' "
                "WHERE status='PENDING' AND created_at_ms<?",
                (now-300_000,),
            )
            rows=db.execute(
                "SELECT signal_id,payload_json FROM signal_delivery_outbox "
                "WHERE status='PENDING' AND created_at_ms>=? ORDER BY created_at_ms,signal_id LIMIT ?",
                (now-300_000,max(1,min(36,int(limit)))),
            ).fetchall()
        cards=[]
        for signal_id,payload in rows:
            try:
                card=json.loads(payload)
                if isinstance(card,dict):
                    card["signal_id"]=signal_id
                    cards.append(card)
            except (TypeError,ValueError):
                continue
        return cards

    def mark_signal_cards_delivered(self, signal_ids: list[str]) -> None:
        ids=[str(x) for x in signal_ids if str(x)]
        if not ids:
            return
        now=int(time.time()*1000)
        with self._connection() as db:
            db.executemany(
                "UPDATE signal_delivery_outbox SET status='SENT',attempts=attempts+1,delivered_at_ms=?,last_error=NULL WHERE signal_id=? AND status='PENDING'",
                [(now,signal_id) for signal_id in ids],
            )

    def record_signal_delivery_failure(self, signal_ids: list[str], error: str) -> None:
        ids=[str(x) for x in signal_ids if str(x)]
        if not ids:
            return
        safe_error=str(error or "delivery failed")[:180]
        with self._connection() as db:
            db.executemany(
                "UPDATE signal_delivery_outbox SET attempts=attempts+1,last_error=? WHERE signal_id=? AND status='PENDING'",
                [(safe_error,signal_id) for signal_id in ids],
            )

    def review_signal_outcomes(self, active_signals: list[dict],
                               bars_by_symbol: dict[str, dict[str, list[dict]]],
                               *, signal_feed_available: bool = True,
                               now_ms: int | None = None) -> list[dict]:
        """Review closed-candle TP/SL first passage as OHLC proxy; ambiguous bars stay ambiguous."""
        now=int(time.time()*1000) if now_ms is None else int(now_ms)
        frame_by_horizon={"SCALP":"M5","SWING":"H1","MULTI_DAY":"H4","REVERSAL":"H1"}
        active_ids=set()
        with self._connection() as db:
            signals_to_review = list(active_signals or [])
            supplied_ids = {str(x.get("signal_id") or "").strip() for x in signals_to_review if isinstance(x,dict)}
            # Continue tracking earlier Workspace Agent candidates after they leave the latest candidate list.
            pending_rows = db.execute(
                "SELECT review_json FROM signal_outcome_reviews WHERE terminal=0 ORDER BY updated_at_ms DESC"
            ).fetchall()
            for (raw_pending,) in pending_rows:
                try:
                    pending = json.loads(raw_pending)
                except (TypeError, ValueError):
                    continue
                pending_id = str(pending.get("signal_id") or "").strip()
                if (not pending_id or pending_id in supplied_ids
                        or not pending_id.startswith(("demo:", "type4:"))
                        or not pending.get("signal_created_ms")):
                    continue
                signals_to_review.append({
                    "signal_id": pending_id, "symbol": pending.get("symbol"),
                    "direction": pending.get("direction"), "horizon": pending.get("horizon"),
                    "timeframe": pending.get("timeframe"),
                    "workspace_project_id": pending.get("workspace_project_id"),
                    "entry": pending.get("entry"), "stop_loss": pending.get("stop_loss"),
                    "take_profits": pending.get("take_profits") or [],
                    "signal_created_ms": pending.get("signal_created_ms"),
                    "expires_at_ms": pending.get("expires_at_ms"),
                })
                supplied_ids.add(pending_id)
            for signal in signals_to_review:
                if not isinstance(signal,dict):
                    continue
                signal_id=str(signal.get("signal_id") or "").strip()
                symbol=str(signal.get("symbol") or "").upper()
                side=str(signal.get("direction") or "").upper()
                horizon=str(signal.get("horizon") or signal.get("cycle") or "").upper()
                if not signal_id or symbol not in {"EURUSD","GBPUSD","USDJPY"} or side not in {"BUY","SELL"}:
                    continue
                active_ids.add(signal_id)
                supplied_timeframe=str(signal.get("timeframe") or "").upper()
                timeframe=supplied_timeframe if supplied_timeframe in {"M5","M15","H1","H4","D1"} else frame_by_horizon.get(horizon,"H1")
                try:
                    entry=float(signal["entry"]); stop=float(signal["stop_loss"])
                    targets=[float(x) for x in signal.get("take_profits",[])]
                except (KeyError,TypeError,ValueError,OverflowError):
                    continue
                if not (entry>0 and stop>0 and 1<=len(targets)<=3):
                    continue
                if not ((side=="BUY" and stop<entry and all(x>entry for x in targets))
                        or (side=="SELL" and stop>entry and all(x<entry for x in targets))):
                    continue
                existing=db.execute("SELECT status,highest_target,last_checked_bar_ts,terminal,review_json "
                                    "FROM signal_outcome_reviews WHERE signal_id=?",(signal_id,)).fetchone()
                if existing:
                    status,highest,last_checked,terminal,raw=existing
                    try: review=json.loads(raw)
                    except (TypeError,ValueError): review={}
                else:
                    status="WAITING_FOR_SOURCE_TIMESTAMP"
                    highest=0;last_checked=0;terminal=0;review={}
                raw_created=signal.get("signal_created_ms")
                try: created=int(raw_created) if raw_created is not None else 0
                except (TypeError,ValueError,OverflowError): created=0
                if created>10**12: pass
                elif created>0: created*=1000
                if not created or created>now+60_000:
                    status="UNVERIFIED_MISSING_OR_INVALID_SIGNAL_TIMESTAMP"
                    review={"method":"CLOSED_OHLC_PROXY","status":status,
                            "note":"زمان واقعی ایجاد سیگنال در منبع موجود نیست؛ نتیجه TP/SL حدس زده نمی‌شود.",
                            "execution_result_confirmed":False}
                elif not terminal:
                    rows=(bars_by_symbol.get(symbol,{}) or {}).get(timeframe,[])
                    clean=[]
                    for row in rows if isinstance(rows,list) else []:
                        if not isinstance(row,dict) or row.get("complete") is False:
                            continue
                        try:
                            stamp=int(row.get("ts"))
                            if stamp<10**12: stamp*=1000
                            o,h,lo,c=(float(row[k]) for k in ("open","high","low","close"))
                        except (TypeError,ValueError,KeyError,OverflowError):
                            continue
                        if stamp<=0 or min(o,h,lo,c)<=0:
                            continue
                        clean.append((stamp,h,lo))
                    clean.sort(key=lambda x:x[0])
                    if not clean:
                        status="INSUFFICIENT_VALIDATED_CANDLES"
                        review={"method":"CLOSED_OHLC_PROXY","status":status,
                                "timeframe":timeframe,"execution_result_confirmed":False}
                    elif created<clean[0][0]:
                        status="LEFT_CENSORED_INSUFFICIENT_HISTORY"
                        review={"method":"CLOSED_OHLC_PROXY","status":status,
                                "timeframe":timeframe,"first_available_bar_ms":clean[0][0],
                                "signal_created_ms":created,
                                "note":"کندل‌های موجود از زمان ایجاد سیگنال شروع نمی‌شوند؛ نتیجه قابل اثبات نیست.",
                                "execution_result_confirmed":False}
                    elif now-clean[-1][0] > {"M5":15*60_000,"H1":3*60*60_000,"H4":12*60*60_000,"D1":72*60*60_000}.get(timeframe,3*60*60_000):
                        status="STALE_CANDLES_NO_REVIEW"
                        review={"method":"CLOSED_OHLC_PROXY","status":status,
                                "timeframe":timeframe,"last_available_bar_ms":clean[-1][0],
                                "execution_result_confirmed":False}
                    else:
                        # The signal candle itself is not used to score its own outcome.
                        new_rows=[x for x in clean if x[0]>created and x[0]>last_checked]
                        for stamp,high_price,low_price in new_rows:
                            stop_hit=(low_price<=stop if side=="BUY" else high_price>=stop)
                            hit_indices=[i+1 for i,target in enumerate(targets)
                                if (high_price>=target if side=="BUY" else low_price<=target)]
                            if stop_hit and hit_indices:
                                status="AMBIGUOUS_SAME_CANDLE"
                                terminal=1
                                review={"method":"CLOSED_OHLC_PROXY","status":status,
                                    "timeframe":timeframe,"ambiguous":True,
                                    "bar_ts":stamp,"stop_touched":True,
                                    "stop_event":{"bar_ts":stamp,"price":stop,"ambiguous":True},
                                    "targets_touched":hit_indices,
                                    "target_events":list(review.get("target_events") or []),
                                    "note":"در یک کندل هم حدضرر و هم حداقل یک هدف لمس شده؛ ترتیب برخورد معلوم نیست.",
                                    "execution_result_confirmed":False}
                                last_checked=stamp
                                break
                            if stop_hit:
                                status=("STOP_LOSS" if highest==0 else f"STOP_AFTER_TP{highest}")
                                terminal=1
                                review={"method":"CLOSED_OHLC_PROXY","status":status,
                                    "timeframe":timeframe,"bar_ts":stamp,
                                    "highest_target_before_stop":highest,
                                    "target_events":list(review.get("target_events") or []),
                                    "stop_event":{"bar_ts":stamp,"price":stop,"confirmed_by":"CLOSED_OHLC"},
                                    "execution_result_confirmed":False,
                                    "note":"برخورد بر اساس OHLC؛ قیمت اجرای Bid/Ask یا هزینه بروکر تأیید نشده است."}
                                last_checked=stamp
                                break
                            if hit_indices:
                                events=list(review.get("target_events") or [])
                                recorded={int(x.get("target") or 0) for x in events if isinstance(x,dict)}
                                for target_index in sorted(hit_indices):
                                    if target_index not in recorded:
                                        events.append({"target":target_index,"price":targets[target_index-1],
                                            "bar_ts":stamp,"confirmed_by":"CLOSED_OHLC"})
                                review["target_events"]=events
                                highest=max(highest,max(hit_indices))
                                status=f"TP{highest}_REACHED"
                                if highest>=len(targets):
                                    terminal=1
                            else:
                                status="OPEN" if highest==0 else f"TP{highest}_REACHED"
                            last_checked=stamp
                            events=list(review.get("target_events") or [])
                            by_target={int(x.get("target") or 0):x for x in events if isinstance(x,dict)}
                            review={"method":"CLOSED_OHLC_PROXY","status":status,
                                "timeframe":timeframe,"last_checked_bar_ts":last_checked,
                                "highest_target_reached":highest,"target_events":events,
                                "tp1":by_target.get(1),"tp2":by_target.get(2),"tp3":by_target.get(3),
                                "stop_event":review.get("stop_event"),
                                "terminal":bool(terminal),
                                "execution_result_confirmed":False,
                                "note":"ردیابی کندل بسته‌شده؛ نتیجه اجرایی واقعی پس از اسپرد/لغزش/کمیسیون اثبات نشده است."}
                            if terminal: break
                        if not new_rows and status in {"WAITING_FOR_SOURCE_TIMESTAMP","INSUFFICIENT_VALIDATED_CANDLES"}:
                            status="WAITING_FOR_CLOSED_BAR"
                            review={"method":"CLOSED_OHLC_PROXY","status":status,
                                    "timeframe":timeframe,"execution_result_confirmed":False}
                raw_expiry=signal.get("expires_at_ms") or signal.get("valid_until_ms")
                try: expiry=int(raw_expiry) if raw_expiry is not None else 0
                except (TypeError,ValueError,OverflowError): expiry=0
                if expiry and expiry<10**12: expiry*=1000
                if expiry and not terminal and int(last_checked or 0)>=expiry:
                    status="EXPIRED"
                    terminal=1
                    review.update({"status":status,"expired_at_ms":expiry,
                        "note":"انقضای صریح ثبت‌شده پس از آخرین کندل معتبر؛ هدف یا حدضرر پیش از انقضا تأیید نشد."})
                events=list(review.get("target_events") or [])
                by_target={int(x.get("target") or 0):x for x in events if isinstance(x,dict)}
                review.update({"signal_id":signal_id,"symbol":symbol,"direction":side,
                    "horizon":horizon,"entry":entry,"stop_loss":stop,"take_profits":targets,
                    "highest_target_reached":int(highest or 0),"target_events":events,
                    "tp1":by_target.get(1),"tp2":by_target.get(2),"tp3":by_target.get(3),
                    "workspace_project_id":signal.get("workspace_project_id") or review.get("workspace_project_id"),
                    "expires_at_ms":expiry or review.get("expires_at_ms"),
                    "source":"WORKSPACE_AGENT" if signal_id.startswith(("demo:","type4:")) else "ELIA_QUANT_BRIDGE",
                    "terminal":bool(terminal),
                    "updated_at_ms":now,"signal_created_ms":created or None,"execution_enabled":False})
                db.execute("""
                    INSERT INTO signal_outcome_reviews(signal_id,symbol,timeframe,status,highest_target,
                        last_checked_bar_ts,terminal,review_json,updated_at_ms)
                    VALUES(?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(signal_id) DO UPDATE SET symbol=excluded.symbol,timeframe=excluded.timeframe,
                        status=excluded.status,highest_target=excluded.highest_target,
                        last_checked_bar_ts=excluded.last_checked_bar_ts,terminal=excluded.terminal,
                        review_json=excluded.review_json,updated_at_ms=excluded.updated_at_ms
                """,(signal_id,symbol,timeframe,status,int(highest or 0),int(last_checked or 0),
                     int(terminal),json.dumps(review,ensure_ascii=False,separators=(",",":")),now))
            if signal_feed_available:
                rows=db.execute("SELECT signal_id,status,highest_target,terminal,review_json FROM signal_outcome_reviews WHERE terminal=0").fetchall()
                for signal_id,status,highest,terminal,raw in rows:
                    if signal_id in active_ids or signal_id.startswith(("demo:", "type4:")):
                        # Workspace candidate outcomes have their own history ledger;
                        # never expire or relabel them as ELIA QUANT core signals.
                        continue
                    try: review=json.loads(raw)
                    except (TypeError,ValueError): review={}
                    status="CORE_NO_LONGER_ACTIVE_NO_TP_SL_CONFIRMATION" if not terminal else status
                    review.update({"status":status,"terminal":bool(terminal),"highest_target_reached":int(highest or 0),
                        "note":"سیگنال دیگر ACTIVE نیست؛ بدون برخورد تأییدشده TP/SL، نتیجه برد/باخت اعلام نمی‌شود.",
                        "updated_at_ms":now,"execution_enabled":False})
                    db.execute("UPDATE signal_outcome_reviews SET status=?,review_json=?,updated_at_ms=? WHERE signal_id=?",
                        (status,json.dumps(review,ensure_ascii=False,separators=(",",":")),now,signal_id))
            # Workspace outcomes remain reviewable indefinitely; only prune the
            # bounded ELIA QUANT bridge review cache.
            db.execute("""
                DELETE FROM signal_outcome_reviews
                WHERE signal_id NOT LIKE 'demo:%' AND signal_id NOT LIKE 'type4:%'
                  AND signal_id NOT IN (
                    SELECT signal_id FROM signal_outcome_reviews
                    WHERE signal_id NOT LIKE 'demo:%' AND signal_id NOT LIKE 'type4:%'
                    ORDER BY updated_at_ms DESC LIMIT 500
                  )
            """)
            rows=db.execute("SELECT signal_id,review_json FROM signal_outcome_reviews ORDER BY updated_at_ms DESC LIMIT 2000").fetchall()
        output=[]
        for signal_id,raw in rows:
            try:item=json.loads(raw)
            except (TypeError,ValueError):item={}
            item["signal_id"]=signal_id
            output.append(item)
        return output

    def enqueue_protection_alerts(self, alerts: list[dict]) -> int:
        """Queue a unique alert only when its signal/action/evidence fingerprint is new."""
        rows=[]
        now=int(time.time()*1000)
        for alert in alerts or []:
            if not isinstance(alert,dict):
                continue
            event_id=str(alert.get("event_id") or "").strip()
            created=int(alert.get("generated_at_ms") or 0)
            if not event_id or created<=0 or created>now+60_000 or now-created>300_000:
                continue
            rows.append((event_id,created,json.dumps(alert,ensure_ascii=False,separators=(",",":"))))
        if not rows:
            return 0
        with self._connection() as db:
            before=db.total_changes
            db.executemany(
                """INSERT INTO protection_alert_outbox(event_id,created_at_ms,payload_json,status)
                   VALUES(?,?,?,'PENDING')
                   ON CONFLICT(event_id) DO UPDATE SET
                     created_at_ms=excluded.created_at_ms,
                     payload_json=excluded.payload_json,
                     status='PENDING', attempts=0, last_error=NULL, delivered_at_ms=NULL
                   WHERE protection_alert_outbox.status='EXPIRED'""",
                rows,
            )
            return db.total_changes-before

    def pending_protection_alerts(self, limit: int=5) -> list[dict]:
        now=int(time.time()*1000)
        with self._connection() as db:
            db.execute("UPDATE protection_alert_outbox SET status='EXPIRED',last_error='alert expired before delivery' WHERE status='PENDING' AND created_at_ms<?",(now-300_000,))
            rows=db.execute("SELECT event_id,payload_json FROM protection_alert_outbox WHERE status='PENDING' AND created_at_ms>=? ORDER BY created_at_ms,event_id LIMIT ?",(now-300_000,max(1,min(10,int(limit))))).fetchall()
        output=[]
        for event_id,payload in rows:
            try:
                item=json.loads(payload)
                if isinstance(item,dict):
                    item["event_id"]=event_id
                    output.append(item)
            except (TypeError,ValueError):
                continue
        return output

    def mark_protection_alerts_delivered(self, event_ids: list[str]) -> None:
        ids=[str(x) for x in event_ids if str(x)]
        if not ids:return
        now=int(time.time()*1000)
        with self._connection() as db:
            db.executemany("UPDATE protection_alert_outbox SET status='SENT',attempts=attempts+1,delivered_at_ms=?,last_error=NULL WHERE event_id=? AND status='PENDING'",[(now,x) for x in ids])

    def record_protection_alert_failure(self, event_ids: list[str], error: str) -> None:
        ids=[str(x) for x in event_ids if str(x)]
        if not ids:return
        safe=str(error or "delivery failed")[:180]
        with self._connection() as db:
            db.executemany("UPDATE protection_alert_outbox SET attempts=attempts+1,last_error=? WHERE event_id=? AND status='PENDING'",[(safe,x) for x in ids])

    def claim_daily_audit(self, audit_day: str) -> bool:
        """Atomically claim one local calendar-day audit; completed days are immutable."""
        now = int(time.time() * 1000)
        with self._connection() as db:
            cur = db.execute(
                """INSERT OR IGNORE INTO daily_audit_runs(audit_day,status,started_at_ms)
                   VALUES(?, 'RUNNING', ?)""",
                (audit_day, now),
            )
            if cur.rowcount == 1:
                return True
            row = db.execute(
                "SELECT status FROM daily_audit_runs WHERE audit_day=?", (audit_day,)
            ).fetchone()
            if row and row[0] == "FAILED":
                db.execute(
                    """UPDATE daily_audit_runs SET status='RUNNING',started_at_ms=?,
                       completed_at_ms=NULL WHERE audit_day=? AND status='FAILED'""",
                    (now, audit_day),
                )
                return db.total_changes > 0
            return False

    def complete_daily_audit(self, audit_day: str, run_id: int, audit: dict) -> None:
        with self._connection() as db:
            db.execute(
                """UPDATE daily_audit_runs SET status='COMPLETED',run_id=?,
                   audit_json=?,completed_at_ms=? WHERE audit_day=?""",
                (int(run_id), json.dumps(audit, ensure_ascii=False), int(time.time()*1000), audit_day),
            )

    def fail_daily_audit(self, audit_day: str) -> None:
        with self._connection() as db:
            db.execute(
                "UPDATE daily_audit_runs SET status='FAILED',completed_at_ms=? WHERE audit_day=? AND status='RUNNING'",
                (int(time.time()*1000), audit_day),
            )

    def completed_daily_audit_days(self, limit: int = 14) -> set[str]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT audit_day FROM daily_audit_runs WHERE status='COMPLETED' ORDER BY audit_day DESC LIMIT ?",
                (max(1, min(int(limit), 90)),),
            ).fetchall()
        return {str(row[0]) for row in rows}

    def summary(self) -> dict[str,Any]:
        with self._connection() as db:
            return {"runs":db.execute("SELECT COUNT(*) FROM runs").fetchone()[0],
                    "candles":db.execute("SELECT COUNT(*) FROM candles").fetchone()[0],
                    "engine_results":db.execute("SELECT COUNT(*) FROM engine_results").fetchone()[0],
                    "backtests":db.execute("SELECT COUNT(*) FROM backtests").fetchone()[0],
                    "reports":db.execute("SELECT COUNT(*) FROM reports").fetchone()[0],
                    "sent_reports":db.execute("SELECT COUNT(*) FROM reports WHERE delivery_status='sent'").fetchone()[0],
                    "pending_signal_deliveries":db.execute("SELECT COUNT(*) FROM signal_delivery_outbox WHERE status='PENDING'").fetchone()[0],
                    "sent_signal_deliveries":db.execute("SELECT COUNT(*) FROM signal_delivery_outbox WHERE status='SENT'").fetchone()[0],
                    "pending_protection_alerts":db.execute("SELECT COUNT(*) FROM protection_alert_outbox WHERE status='PENDING'").fetchone()[0],
                    "sent_protection_alerts":db.execute("SELECT COUNT(*) FROM protection_alert_outbox WHERE status='SENT'").fetchone()[0],
                    "last_run":db.execute("SELECT id,status,finished_at_ms FROM runs ORDER BY id DESC LIMIT 1").fetchone()}
