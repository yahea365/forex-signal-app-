"""ELIA QUANT quality governance: veto health, promotion, diagnostics and display helpers.

All outputs are research/monitoring metadata. No broker execution, order sizing or
automatic position management is performed here.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

DB_ENV = "ELIA_QUANT_SIGNAL_DB"
HARD_VETOES = {
    "INVALID_DIRECTION", "INVALID_ENTRY", "INVALID_STOP", "INVALID_TARGETS",
    "INVALID_PRICE_DATA", "HIGH_MODEL_UNCERTAINTY",
}


def _db_path(path: str | None = None) -> str:
    return path or os.environ.get(DB_ENV, "/data/elia_quant_signal_history.sqlite3")


def _connect(path: str | None = None):
    db = _db_path(path)
    if db != ":memory:":
        from pathlib import Path
        Path(db).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    return con


def _wilson_interval(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 1.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    margin = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / denom
    return (max(0.0, center - margin), min(1.0, center + margin))


class VetoBalancer:
    """Track veto rates over a rolling window and soften excessive non-hard vetoes.

    The cap is diagnostic and conservative: hard data/price-integrity vetoes are
    never disabled. A soft veto is retained as a reason and only changes a
    research risk-budget annotation; it does not calculate trading volume.
    """

    def __init__(self, ledger: Any = None, max_reject_pct: float = 0.40,
                 window_hours: int = 24, path: str | None = None):
        self.ledger = ledger
        self.max_reject_pct = max(0.05, min(0.95, float(max_reject_pct)))
        self.window = timedelta(hours=max(1, int(window_hours)))
        self.path = path

    def check_veto_health(self, now: datetime | None = None) -> dict[str, dict[str, Any]]:
        """Classify veto evidence by resolved counterfactual outcomes, never by frequency alone."""
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        since_ms = int((now - self.window).timestamp() * 1000)
        con = _connect(self.path)
        try:
            exists = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='observer_candidates'"
            ).fetchone()
            if not exists:
                return {}
            rows = con.execute(
                """SELECT decision,reason_codes_json,outcome FROM observer_candidates
                   WHERE created_ms >= ?""", (since_ms,)
            ).fetchall()
        finally:
            con.close()
        buckets: dict[str, dict[str, int]] = {}
        for row in rows:
            try:
                reasons = json.loads(row["reason_codes_json"] or "[]")
            except (TypeError, ValueError):
                reasons = []
            outcome = str(row["outcome"] or "").upper()
            decision = str(row["decision"] or "").upper()
            for name in set(str(x) for x in reasons if x):
                item = buckets.setdefault(name, {"candidates": 0, "blocked": 0,
                    "tp": 0, "sl": 0, "timeout": 0, "expired": 0})
                item["candidates"] += 1
                if decision in ("REJECTED", "BLOCKED", "WATCHLIST", "REVIEW"):
                    item["blocked"] += 1
                if outcome in ("TP1", "TP2", "TP3"):
                    item["tp"] += 1
                elif outcome == "SL":
                    item["sl"] += 1
                elif outcome == "TIMEOUT":
                    item["timeout"] += 1
                elif outcome in ("EXPIRED", "CANCELLED"):
                    item["expired"] += 1
        health: dict[str, dict[str, Any]] = {}
        total = len(rows)
        for name, item in buckets.items():
            resolved = item["tp"] + item["sl"]
            win_rate = item["tp"] / resolved if resolved else None
            lo, hi = _wilson_interval(item["tp"], resolved)
            if name in HARD_VETOES:
                status = "HARD_VETO"
            elif resolved >= 20 and win_rate is not None and win_rate > 0.55 and lo > 0.45:
                status = "REVIEW_SOFTEN"
            elif resolved >= 20 and win_rate is not None and win_rate < 0.40 and hi < 0.55:
                status = "SUPPORTED_BY_OUTCOMES"
            else:
                status = "INSUFFICIENT_EVIDENCE"
            health[name] = {
                "count": item["candidates"], "blocked_candidates": item["blocked"],
                "total_candidates": total, "resolved": resolved,
                "tp_first": item["tp"], "sl_first": item["sl"],
                "timeouts": item["timeout"], "expired": item["expired"],
                "win_rate": round(win_rate, 4) if win_rate is not None else None,
                "wilson_ci_95": [round(lo, 4), round(hi, 4)] if resolved else None,
                "status": status,
                "policy": ("NEVER_SOFTEN_DATA_OR_PRICE_INTEGRITY" if status == "HARD_VETO"
                           else "COUNTERFACTUAL_EVIDENCE_SUPPORTS_KEEP" if status == "SUPPORTED_BY_OUTCOMES"
                           else "REVIEW_SOFTEN_WITHOUT_AUTOMATIC_DISABLE" if status == "REVIEW_SOFTEN"
                           else "KEEP_CURRENT_POLICY_UNTIL_MORE_RESOLVED_DATA"),
                "execution_enabled": False,
            }
        return health

    def apply_soft_mode(self, veto_name: str, signal: dict[str, Any],
                        multiplier: float = 0.75, disabled: bool = False) -> dict[str, Any]:
        meta = signal.get("risk_governance")
        if not isinstance(meta, dict):
            meta = {}
        soft = list(meta.get("soft_vetoes") or [])
        if veto_name not in soft:
            soft.append(veto_name)
        bounded = max(0.0, min(1.0, float(multiplier)))
        previous = _finite(meta.get("risk_budget_multiplier"))
        meta["risk_budget_multiplier"] = min(previous if previous is not None else 1.0, bounded)
        meta["soft_vetoes"] = soft
        meta["veto_policy"] = "DISABLED" if disabled else "SOFT_MODE"
        meta["execution_enabled"] = False
        signal["risk_governance"] = meta
        return signal


class PromotionRule:
    """Explicit WATCHLIST -> ACTIVE gate; never promotes on score alone."""

    def __init__(self, score_threshold: float = 3.50,
                 uncertainty_max: float = 0.50,
                 require_corroboration: bool = True):
        self.score_threshold = float(score_threshold)
        self.uncertainty_max = float(uncertainty_max)
        self.require_corroboration = bool(require_corroboration)

    def evaluate(self, signal: dict[str, Any], context: dict[str, Any] | None = None) -> dict[str, Any]:
        context = context or {}
        score = _finite(signal.get("score"))
        uncertainty = _finite(signal.get("uncertainty"))
        engines = signal.get("contributing_engines")
        if engines is None:
            engines = signal.get("motor_observers") or []
        confirmed_engines: list[str] = []
        if isinstance(engines, dict):
            for name, value in engines.items():
                if value in (False, None, "WAIT", "UNAVAILABLE", "NOT_TRAINED_OR_NOT_VALIDATED"):
                    continue
                if isinstance(value, dict):
                    status = str(value.get("status") or value.get("state") or "").upper()
                    if status not in ("SIGNAL", "ACTIVE", "BUY", "SELL", "READY", "AVAILABLE", "CLEAR"):
                        continue
                confirmed_engines.append(str(name))
        elif isinstance(engines, (list, tuple, set)):
            for value in engines:
                if isinstance(value, dict):
                    name = str(value.get("motor_id") or value.get("engine") or "").strip()
                    status = str(value.get("status") or value.get("state") or "").upper()
                    if name and status in ("SIGNAL", "ACTIVE", "BUY", "SELL", "READY", "AVAILABLE", "CLEAR"):
                        confirmed_engines.append(name)
                elif str(value).upper() not in ("", "WAIT", "UNAVAILABLE", "NOT_TRAINED_OR_NOT_VALIDATED"):
                    confirmed_engines.append(str(value))
        confirmed_engines = list(dict.fromkeys(confirmed_engines))
        checks = {
            # SELL scores are directional and may be negative.
            "score_ok": score is not None and abs(score) >= self.score_threshold,
            "uncertainty_ok": uncertainty is not None and uncertainty <= self.uncertainty_max,
            "session_ok": bool(context.get("session_ok", signal.get("session_ok", False))),
            "gates_passed": not bool(context.get("gates_blocked", signal.get("gates_blocked", False))),
            "corroboration_ok": (len(confirmed_engines) >= 2) if self.require_corroboration else True,
        }
        passed = all(checks.values())
        return {
            "status": "ACTIVE" if passed else "WATCHLIST",
            "checks": checks,
            "failed": [key for key, value in checks.items() if not value],
            "score_threshold": self.score_threshold,
            "uncertainty_max": self.uncertainty_max,
            "confirmed_engines": confirmed_engines,
            "execution_enabled": False,
        }


def _finite(value: Any) -> float | None:
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError, OverflowError):
        return None


class DirectionDiagnostic:
    """Detect one-sided candidate generation; reports a warning, never flips signals."""

    def __init__(self, ledger: Any = None, window_hours: int = 6, path: str | None = None):
        self.ledger = ledger
        self.window_hours = max(1, int(window_hours))
        self.path = path

    def check(self) -> dict[str, Any]:
        since = int((time.time() - self.window_hours * 3600) * 1000)
        con = _connect(self.path)
        try:
            exists = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='observer_candidates'"
            ).fetchone()
            if not exists:
                return {"status": "NO_OBSERVER_DATA", "counts": {}, "total": 0}
            rows = con.execute(
                """SELECT direction,COUNT(*) n FROM observer_candidates
                   WHERE created_ms >= ? GROUP BY direction""", (since,)
            ).fetchall()
        finally:
            con.close()
        counts = {str(r["direction"]).upper(): int(r["n"]) for r in rows}
        total = sum(counts.values())
        if total < 10:
            return {"status": "INSUFFICIENT_DATA", "counts": counts, "total": total}
        buy = counts.get("BUY", 0) / total
        sell = counts.get("SELL", 0) / total
        if sell > 0.90:
            state = "BUG_ALL_SELL_SUSPECTED"
        elif buy > 0.90:
            state = "BUG_ALL_BUY_SUSPECTED"
        else:
            state = "OK"
        return {"status": state, "buy_pct": round(buy, 3),
                "sell_pct": round(sell, 3), "counts": counts, "total": total}

    def diagnose_engines(self) -> dict[str, Any]:
        since = int((time.time() - 24 * 3600) * 1000)
        con = _connect(self.path)
        try:
            exists = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='observer_candidates'"
            ).fetchone()
            if not exists:
                return {"suspicious_engines": [], "detail": {}, "state": "NO_OBSERVER_DATA"}
            rows = con.execute(
                """SELECT engine,direction,COUNT(*) n FROM observer_candidates
                   WHERE created_ms >= ? GROUP BY engine,direction""", (since,)
            ).fetchall()
        finally:
            con.close()
        detail: dict[str, dict[str, int]] = {}
        for row in rows:
            detail.setdefault(str(row["engine"]), {"BUY": 0, "SELL": 0})[
                str(row["direction"]).upper()
            ] = int(row["n"])
        suspicious = []
        for engine, counts in detail.items():
            if sum(counts.values()) >= 5 and (not counts["BUY"] or not counts["SELL"]):
                suspicious.append({"engine": engine,
                                   "issue": "never_BUY" if not counts["BUY"] else "never_SELL"})
        return {"suspicious_engines": suspicious, "detail": detail}


class PairEngineCheck:
    """Audit per-pair output, including engine diagnostics when no signal was emitted."""

    def verify_all_pairs(self, analysis: dict[str, Any],
                         expected_pairs: Iterable[str] = ("EURUSD", "GBPUSD", "USDJPY")) -> dict[str, Any]:
        symbols = analysis.get("symbols") if isinstance(analysis, dict) else {}
        symbols = symbols if isinstance(symbols, dict) else {}
        report: dict[str, Any] = {}
        for pair in expected_pairs:
            item = symbols.get(pair)
            if not isinstance(item, dict):
                report[pair] = {"state": "NO_PAIR_OUTPUT", "signals": 0, "engines": {},
                                "engine_diagnostics": {}, "data_state": "NO_PAIR_OUTPUT"}
                continue
            signals = item.get("signals") or []
            if not isinstance(signals, list):
                signals = []
            counts: Counter[str] = Counter()
            for signal in signals:
                if isinstance(signal, dict):
                    engine = str(signal.get("motor_id") or signal.get("engine") or signal.get("source") or "UNKNOWN")
                    counts[engine] += 1
            diagnostics = item.get("engine_diagnostics") if isinstance(item.get("engine_diagnostics"), dict) else {}
            core = item.get("eight_core") if isinstance(item.get("eight_core"), dict) else {}
            core_rows = core.get("cores") if isinstance(core.get("cores"), list) else []
            core_status = {str(x.get("name") or x.get("id") or "UNKNOWN"): str(x.get("status") or "UNKNOWN").upper()
                           for x in core_rows if isinstance(x, dict)}
            usd = item.get("usd_jpy_engines") if isinstance(item.get("usd_jpy_engines"), dict) else {}
            usd_motors = usd.get("motors") if isinstance(usd.get("motors"), dict) else {}
            engine_status = {}
            for name, value in diagnostics.items():
                if isinstance(value, dict):
                    engine_status[str(name)] = {
                        "status": str(value.get("status") or "UNKNOWN").upper(),
                        "reasons": value.get("reasons") or [],
                    }
                else:
                    engine_status[str(name)] = {"status": str(value).upper(), "reasons": []}
            for name, value in usd_motors.items():
                if isinstance(value, dict):
                    engine_status[str(name)] = {
                        "status": "AVAILABLE" if value.get("available") else "NO_DATA",
                        "reason": value.get("reason"),
                    }
            for name, status in core_status.items():
                engine_status.setdefault(name, {"status": status, "reasons": []})
            data_state = (item.get("data_state") or item.get("status")
                          or usd.get("state") or item.get("market_status") or "NOT_EXPOSED")
            report[pair] = {
                "state": "READY" if signals or engine_status else "NO_ENGINE_DIAGNOSTICS",
                "signals": len(signals),
                "engines": dict(counts),
                "engine_diagnostics": engine_status,
                "data_state": data_state,
                "execution_enabled": False,
            }
        return report

def _timestamp_ms(value: Any) -> float | None:
    stamp = _finite(value)
    if stamp is None:
        return None
    return stamp * 1000.0 if abs(stamp) < 100_000_000_000 else stamp


def dedupe_signals(signals: list[dict[str, Any]], time_window_minutes: int = 15) -> list[dict[str, Any]]:
    """Collapse same pair/direction/entry setups while preserving every motor marker.

    The newest row is the visible representative; other motor outputs remain
    attached in contributing_engines and merged_engine_signals for auditability.
    """
    window_ms = max(1, int(time_window_minutes)) * 60_000
    prepared, passthrough = [], []
    for index, sig in enumerate(signals or []):
        if not isinstance(sig, dict):
            continue
        pair = str(sig.get("symbol") or sig.get("pair") or "").upper()
        direction = str(sig.get("direction") or "").upper()
        entry = _finite(sig.get("entry"))
        pip = _finite(sig.get("pip_size")) or (0.01 if pair.endswith("JPY") else 0.0001)
        raw_stamp = sig.get("timestamp_ms")
        if raw_stamp is None: raw_stamp = sig.get("created_ms")
        if raw_stamp is None: raw_stamp = sig.get("ts")
        stamp = _finite(raw_stamp) if raw_stamp is not None else _timestamp_ms(sig.get("timestamp"))
        if not pair or direction not in ("BUY", "SELL") or entry is None or pip <= 0 or stamp is None:
            passthrough.append((index, sig))
            continue
        engine = str(sig.get("motor_id") or (sig.get("meta_decision") or {}).get("motor_id")
                     or sig.get("engine") or sig.get("source") or "UNKNOWN")
        prepared.append((stamp, index, (pair, direction), entry, pip, engine, sig))

    kept = []
    for stamp, index, identity, entry, pip, engine, sig in sorted(
            prepared, key=lambda x: (x[0], x[1]), reverse=True):
        match = None
        for position, (old_stamp, old_identity, old_entry, old_pip, old_sig, old_engines) in enumerate(kept):
            if (old_identity == identity and abs(stamp - old_stamp) <= window_ms
                    and abs(entry - old_entry) <= 2.0 * max(pip, old_pip)):
                match = position
                break
        if match is None:
            engines = list(dict.fromkeys([engine] + list(sig.get("contributing_engines") or [])))
            sig["contributing_engines"] = engines
            sig["engine_markers"] = list(dict.fromkeys([engine] + list(sig.get("engine_markers") or [])))
            kept.append((stamp, identity, entry, pip, sig, engines))
        else:
            old_stamp, old_identity, old_entry, old_pip, old_sig, old_engines = kept[match]
            incoming = list(dict.fromkeys([engine] + list(sig.get("contributing_engines") or [])))
            merged_engines = list(dict.fromkeys(old_engines + incoming))
            old_sig["contributing_engines"] = merged_engines
            old_sig["engine_markers"] = merged_engines
            details = list(old_sig.get("merged_engine_signals") or [])
            details.append({
                "engine": engine, "direction": direction, "entry": entry,
                "score": sig.get("score"), "score_display": sig.get("score_display"),
                "created_ms": sig.get("created_ms") or sig.get("timestamp_ms"),
                "meta_decision": sig.get("meta_decision"),
            })
            old_sig["merged_engine_signals"] = details
            kept[match] = (old_stamp, old_identity, old_entry, old_pip, old_sig, merged_engines)

    merged = [(stamp, sig) for stamp, _, _, _, sig, _ in kept]
    for _, sig in passthrough:
        raw_stamp = sig.get("timestamp_ms")
        if raw_stamp is None: raw_stamp = sig.get("created_ms")
        if raw_stamp is None: raw_stamp = sig.get("ts")
        stamp = _finite(raw_stamp) if raw_stamp is not None else _timestamp_ms(sig.get("timestamp"))
        merged.append((stamp or 0, sig))
    return [sig for _, sig in sorted(merged, key=lambda x: x[0], reverse=True)]

def format_score(score: Any, scale_max: float | None = None,
                 active_threshold: float = 3.50) -> dict[str, Any]:
    """Format a score without presenting an uncalibrated score as win probability."""
    value = _finite(score)
    if value is None:
        return {"raw": None, "display": "N/A", "confidence_pct": None,
                "verdict": "نامشخص", "is_probability": False}
    if scale_max is None or not math.isfinite(float(scale_max)) or float(scale_max) <= 0:
        return {"raw": value, "display": f"{value:+.2f} · امتیاز خام (مقیاس تأییدنشده)",
                "confidence_pct": None, "verdict": "بدون کالیبراسیون",
                "above_active_threshold": None, "is_probability": False}
    maximum = float(scale_max)
    pct = min(100.0, abs(value) / maximum * 100.0)
    verdict = "قوی" if abs(value) >= active_threshold else "زیر آستانه"
    return {
        "raw": value, "display": f"{value:+.2f} / {maximum:.2f} · امتیاز جهت‌گیری ({pct:.0f}% از مقیاس)",
        "confidence_pct": None, "scale_position_pct": round(pct, 1),
        "verdict": verdict, "above_active_threshold": abs(value) >= active_threshold,
        "is_probability": False,
    }



class SignalResolver:
    """Thin adapter over the existing OBSERVER ledger resolver.

    The ledger already stores every candidate decision (including REJECTED and
    WATCHLIST) separately from the live signal-history table. This adapter makes
    pending/resolved state explicit without mixing counterfactual outcomes with
    executed trades.
    """

    def __init__(self, ledger: Any = None, max_age_hours: int = 168, path: str | None = None):
        self.ledger = ledger
        self.max_age_hours = max(1, int(max_age_hours))
        self.path = path

    def get_pending_signals(self) -> list[dict[str, Any]]:
        con = _connect(self.path)
        try:
            exists = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='observer_candidates'"
            ).fetchone()
            if not exists:
                return []
            rows = con.execute(
                """SELECT candidate_id AS id,symbol AS pair,direction,entry,stop_loss AS sl,
                          take_profits_json AS tps,created_ms,decision AS status,expiry_ms,
                          engine,cycle,reason_codes_json
                   FROM observer_candidates WHERE outcome IS NULL ORDER BY created_ms"""
            ).fetchall()
            now_ms = int(time.time() * 1000)
            output = []
            for row in rows:
                item = dict(row)
                try:
                    item["tps"] = json.loads(item.get("tps") or "[]")
                except (TypeError, ValueError):
                    item["tps"] = []
                try:
                    item["reason_codes"] = json.loads(item.pop("reason_codes_json", "[]") or "[]")
                except (TypeError, ValueError):
                    item["reason_codes"] = []
                age_ms = max(0, now_ms - int(item.get("created_ms") or now_ms))
                item["age_hours"] = round(age_ms / 3_600_000, 2)
                item["expired"] = bool(item.get("expiry_ms") and now_ms >= int(item["expiry_ms"]))
                item["resolver_state"] = "EXPIRED_PENDING_COUNTERFACTUAL" if item["expired"] else "PENDING"
                item["expired"] = bool(item["expired"] or item["age_hours"] > self.max_age_hours)
                item["resolver_state"] = "EXPIRED_PENDING_COUNTERFACTUAL" if item["expired"] else "PENDING"
                item["needs_resolution"] = True
                # Never hide an unresolved rejected/watchlist candidate merely because it is old.
                output.append(item)
            return output
        finally:
            con.close()

    def resolve_batch(self, snapshot: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
        from .observer import update_counterfactuals
        if now is not None:
            snapshot = dict(snapshot)
            snapshot["now_ms"] = int(now.timestamp() * 1000)
        return update_counterfactuals(snapshot, self.path, max_age_hours=self.max_age_hours)

    def counterfactual_full_report(self) -> dict[str, Any]:
        con = _connect(self.path)
        try:
            exists = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='observer_candidates'"
            ).fetchone()
            if not exists:
                return {}
            rows = con.execute(
                """SELECT decision,outcome,COUNT(*) n,AVG(mfe_pips) avg_mfe,
                          AVG(mae_pips) avg_mae
                   FROM observer_candidates WHERE outcome IS NOT NULL
                   GROUP BY decision,outcome ORDER BY decision,outcome"""
            ).fetchall()
        finally:
            con.close()
        report: dict[str, Any] = {}
        weighted: dict[str, dict[str, float]] = {}
        for row in rows:
            status = str(row["decision"])
            item = report.setdefault(status, {"total": 0, "outcomes": {}, "win_rate": None,
                                               "avg_mfe_pips": None, "avg_mae_pips": None})
            item["outcomes"][str(row["outcome"])] = int(row["n"])
            item["total"] += int(row["n"])
            acc = weighted.setdefault(status, {"mfe": 0.0, "mae": 0.0, "n": 0.0})
            n = int(row["n"])
            acc["mfe"] += float(row["avg_mfe"] or 0.0) * n
            acc["mae"] += float(row["avg_mae"] or 0.0) * n
            acc["n"] += n
        for status, item in report.items():
            wins = sum(n for outcome, n in item["outcomes"].items() if outcome.startswith("TP"))
            decisive = wins + item["outcomes"].get("SL", 0)
            item["win_rate"] = round(wins / decisive, 4) if decisive else None
            acc = weighted[status]
            item["avg_mfe_pips"] = round(acc["mfe"] / acc["n"], 2) if acc["n"] else None
            item["avg_mae_pips"] = round(acc["mae"] / acc["n"], 2) if acc["n"] else None
        return report
