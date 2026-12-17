"""Durable SQLite journal for runs, source candles, engine results and reports."""
from __future__ import annotations
import json
import sqlite3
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

    def _init(self):
        with self._connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY AUTOINCREMENT, started_at_ms INTEGER NOT NULL, finished_at_ms INTEGER, status TEXT NOT NULL, details_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS candles(symbol TEXT NOT NULL,timeframe TEXT NOT NULL,ts INTEGER NOT NULL,source TEXT NOT NULL,ohlc_json TEXT NOT NULL,PRIMARY KEY(symbol,timeframe,ts));
            CREATE TABLE IF NOT EXISTS engine_results(id INTEGER PRIMARY KEY AUTOINCREMENT,run_id INTEGER NOT NULL REFERENCES runs(id),engine_id TEXT NOT NULL,symbol TEXT NOT NULL,horizon TEXT NOT NULL,status TEXT NOT NULL,evidence_state TEXT NOT NULL,result_json TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_engine_symbol ON engine_results(symbol,engine_id,id);
            CREATE TABLE IF NOT EXISTS backtests(id INTEGER PRIMARY KEY AUTOINCREMENT,run_id INTEGER NOT NULL REFERENCES runs(id),symbol TEXT NOT NULL,timeframe TEXT NOT NULL,result_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY AUTOINCREMENT,run_id INTEGER NOT NULL REFERENCES runs(id),created_at_ms INTEGER NOT NULL,delivery_status TEXT NOT NULL,message TEXT NOT NULL,report_digest TEXT);
            """)
            columns={row[1] for row in db.execute("PRAGMA table_info(reports)")}
            if "report_digest" not in columns:
                db.execute("ALTER TABLE reports ADD COLUMN report_digest TEXT")

    def start_run(self, details: dict) -> int:
        with self._connect() as db:
            cur=db.execute("INSERT INTO runs(started_at_ms,status,details_json) VALUES(?,?,?)",
                (int(time.time()*1000),"RUNNING",json.dumps(details,ensure_ascii=False)))
            return int(cur.lastrowid)

    def save_candles(self, symbol: str, timeframe: str, source: str, candles: list[dict]) -> None:
        with self._connect() as db:
            db.executemany("INSERT OR REPLACE INTO candles(symbol,timeframe,ts,source,ohlc_json) VALUES(?,?,?,?,?)",
                [(symbol,timeframe,int(c["ts"]),source,json.dumps(c,separators=(",",":"))) for c in candles])

    def save_engine_results(self, run_id: int, results: list[dict]) -> None:
        with self._connect() as db:
            db.executemany("INSERT INTO engine_results(run_id,engine_id,symbol,horizon,status,evidence_state,result_json) VALUES(?,?,?,?,?,?,?)",
                [(run_id,r["engine_id"],r["symbol"],r["horizon"],r["status"],r["evidence_state"],json.dumps(r,ensure_ascii=False,separators=(",",":"))) for r in results])

    def save_backtests(self, run_id: int, results: list[dict]) -> None:
        with self._connect() as db:
            db.executemany("INSERT INTO backtests(run_id,symbol,timeframe,result_json) VALUES(?,?,?,?)",
                [(run_id,r["symbol"],r["timeframe"],json.dumps(r,ensure_ascii=False,separators=(",",":"))) for r in results])

    def finish_run(self, run_id: int, status: str, details: dict) -> None:
        with self._connect() as db:
            db.execute("UPDATE runs SET finished_at_ms=?,status=?,details_json=? WHERE id=?",
                (int(time.time()*1000),status,json.dumps(details,ensure_ascii=False),run_id))

    def should_deliver_report(self, digest: str, min_interval_seconds: int=900, *, now_ms: int | None=None) -> bool:
        """Send only changed reports and enforce a minimum interval between Telegram messages."""
        now=int(time.time()*1000) if now_ms is None else int(now_ms)
        with self._connect() as db:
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
        with self._connect() as db:
            db.execute("INSERT INTO reports(run_id,created_at_ms,delivery_status,message,report_digest) VALUES(?,?,?,?,?)",
                (run_id,int(time.time()*1000),status,message,digest))

    def summary(self) -> dict[str,Any]:
        with self._connect() as db:
            return {"runs":db.execute("SELECT COUNT(*) FROM runs").fetchone()[0],
                    "candles":db.execute("SELECT COUNT(*) FROM candles").fetchone()[0],
                    "engine_results":db.execute("SELECT COUNT(*) FROM engine_results").fetchone()[0],
                    "backtests":db.execute("SELECT COUNT(*) FROM backtests").fetchone()[0],
                    "reports":db.execute("SELECT COUNT(*) FROM reports").fetchone()[0],
                    "sent_reports":db.execute("SELECT COUNT(*) FROM reports WHERE delivery_status='sent'").fetchone()[0],
                    "last_run":db.execute("SELECT id,status,finished_at_ms FROM runs ORDER BY id DESC LIMIT 1").fetchone()}
