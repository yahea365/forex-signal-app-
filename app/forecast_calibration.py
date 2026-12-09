"""Online forecast calibration ledger and fail-closed probability calibration.

Forecasts are recorded once per engine/symbol/horizon/origin candle. Outcomes are
resolved only after the target horizon has elapsed using subsequent real M15 bars.
Temperature scaling is enabled only after a sufficiently large, class-diverse
out-of-sample ledger exists. No trade execution is performed.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime, timezone

STEPS = {
    # Calendar-time equivalent in M15 bars; retained for target_ts metadata.
    "30m": 2, "4h": 16, "24h": 96,
    "6h": 24, "3d": 288, "7d": 672, "14d": 1344, "30d": 2880,
}
HORIZON_SPECS = {
    "30m": {"M15": 2}, "4h": {"M15": 16},
    "24h": {"M15": 96, "H4": 6},
    "6h": {"M15": 24}, "3d": {"H1": 72},
    "7d": {"H4": 42}, "14d": {"H4": 84}, "30d": {"H4": 180},
}
DEFAULT_TIMEFRAME = {
    "30m": "M15", "4h": "M15", "24h": "H4",
    "6h": "M15", "3d": "H1", "7d": "H4", "14d": "H4", "30d": "H4",
}
TIMEFRAME_MS = {"M15": 900_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}
MIN_CALIBRATION_SAMPLES = 100
MIN_PER_CLASS = 15
TEMPERATURES = (0.55, 0.7, 0.85, 1.0, 1.2, 1.5, 1.8, 2.2, 2.8, 3.5)


def _db_path():
    # Always share the application's canonical durable SQLite database first.
    # An obsolete FX_FORECAST_DB_PATH override can point outside the mounted volume
    # and break both forecast endpoints while the rest of the app remains healthy.
    configured = os.environ.get("FX_APP_DB_PATH", "").strip() or os.environ.get("FX_FORECAST_DB_PATH", "").strip()
    return Path(configured).expanduser() if configured else Path(__file__).resolve().parents[1] / "data" / "fx_app_history.sqlite3"


def _connect():
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.execute("""CREATE TABLE IF NOT EXISTS forecast_calibration_ledger (
        engine TEXT NOT NULL, symbol TEXT NOT NULL, horizon TEXT NOT NULL,
        origin_ts INTEGER NOT NULL, target_ts INTEGER NOT NULL, origin_close REAL NOT NULL,
        flat_threshold REAL NOT NULL, probabilities TEXT NOT NULL, outcome INTEGER,
        resolved_ts INTEGER, created_at TEXT NOT NULL,
        PRIMARY KEY(engine,symbol,horizon,origin_ts))""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_calibration_pending ON forecast_calibration_ledger(outcome,target_ts)")
    columns = {row[1] for row in con.execute("PRAGMA table_info(forecast_calibration_ledger)")}
    if "timeframe" not in columns:
        con.execute("ALTER TABLE forecast_calibration_ledger ADD COLUMN timeframe TEXT NOT NULL DEFAULT 'M15'")
        # Migrate only pre-existing rows once; never overwrite native TF on new records.
        con.execute("UPDATE forecast_calibration_ledger SET timeframe='H4' WHERE engine='predictive_ai' AND horizon='24h'")
        con.execute("UPDATE forecast_calibration_ledger SET timeframe='H1' WHERE engine='statistical' AND horizon='3d'")
        con.execute("UPDATE forecast_calibration_ledger SET timeframe='H4' WHERE engine='statistical' AND horizon IN ('7d','14d','30d')")
    con.execute("""CREATE TABLE IF NOT EXISTS forecast_market_bars (
        symbol TEXT NOT NULL, timeframe TEXT NOT NULL, ts INTEGER NOT NULL,
        open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL,
        PRIMARY KEY(symbol,timeframe,ts))""")
    bar_columns = {row[1] for row in con.execute("PRAGMA table_info(forecast_market_bars)")}
    if "open" not in bar_columns:
        con.execute("ALTER TABLE forecast_market_bars ADD COLUMN open REAL NOT NULL DEFAULT 0")
        con.execute("UPDATE forecast_market_bars SET open=close WHERE open<=0")
    return con


def _bars(snapshot, symbol, timeframe="M15"):
    raw = (((snapshot or {}).get("bars") or {}).get(symbol) or {}).get(timeframe) or []
    rows = {}
    for item in raw:
        try:
            if item.get("complete") is False:
                continue
            ts = int(item.get("ts", item.get("timestamp")))
            close = float(item["close"])
            open_price = float(item.get("open", close))
            high, low = float(item["high"]), float(item["low"])
            if (ts > 0 and min(open_price, close) > 0
                    and high >= max(open_price, close)
                    and low <= min(open_price, close)):
                rows[ts] = (open_price, high, low, close)
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    return sorted((ts, *v) for ts, v in rows.items())


MODEL_HISTORY_LIMITS = {"M15": 1200, "H1": 1000, "H4": 500, "D1": 500}


def merge_persisted_market_history(snapshot):
    """Merge stored closed OHLC bars into a forecast-only snapshot."""
    if not isinstance(snapshot, dict):
        return {}
    merged = dict(snapshot)
    bars = dict(snapshot.get("bars") or {})
    merged["bars"] = bars
    with closing(_connect()) as con:
        for symbol in ("EURUSD", "GBPUSD"):
            symbol_bars = dict(bars.get(symbol) or {})
            for timeframe, limit in MODEL_HISTORY_LIMITS.items():
                by_ts = {}
                for row in symbol_bars.get(timeframe) or []:
                    try:
                        if not isinstance(row, dict) or row.get("complete") is False:
                            continue
                        ts = int(row.get("ts", row.get("timestamp")))
                        if ts > 0:
                            by_ts[ts] = dict(row)
                    except (TypeError, ValueError, AttributeError):
                        continue
                stored = con.execute(
                    "SELECT ts,open,high,low,close FROM forecast_market_bars "
                    "WHERE symbol=? AND timeframe=? ORDER BY ts DESC LIMIT ?",
                    (symbol, timeframe, limit),
                ).fetchall()
                for ts, open_price, high, low, close in reversed(stored):
                    if (open_price > 0 and close > 0
                            and high >= max(open_price, close)
                            and low <= min(open_price, close)):
                        by_ts.setdefault(ts, {
                            "ts": ts, "open": open_price, "high": high, "low": low,
                            "close": close, "complete": True, "source": "forecast_market_history",
                        })
                rows = sorted(by_ts.values(), key=lambda row: int(row.get("ts", row.get("timestamp", 0))))
                symbol_bars[timeframe] = rows[-limit:]
            bars[symbol] = symbol_bars
    return merged


def _classify(origin_close, future_close, threshold):
    # Forecast modules publish flat_threshold in absolute price units.
    move_price = future_close - origin_close
    return 2 if move_price > threshold else (0 if move_price < -threshold else 1)


def _softmax_temperature(probs, temperature):
    logits = [math.log(max(1e-8, min(1.0, p))) / temperature for p in probs]
    peak = max(logits)
    exps = [math.exp(x - peak) for x in logits]
    total = sum(exps) or 1.0
    return [x / total for x in exps]


def _metrics(records, temperature=1.0):
    if not records:
        return None
    brier = 0.0
    logloss = 0.0
    correct = 0
    bins = [{"n": 0, "confidence": 0.0, "accuracy": 0.0} for _ in range(10)]
    class_counts = [0, 0, 0]
    for probs, actual in records:
        p = _softmax_temperature(probs, temperature)
        class_counts[actual] += 1
        pred = max(range(3), key=lambda k: p[k])
        correct += pred == actual
        brier += sum((p[k] - (1.0 if k == actual else 0.0)) ** 2 for k in range(3)) / 3.0
        logloss -= math.log(max(1e-8, p[actual]))
        conf = max(p); idx = min(9, int(conf * 10))
        bins[idx]["n"] += 1
        bins[idx]["confidence"] += conf
        bins[idx]["accuracy"] += float(pred == actual)
    n = len(records)
    reliability = []
    ece = 0.0
    for i, b in enumerate(bins):
        if not b["n"]:
            continue
        confidence = b["confidence"] / b["n"]
        accuracy = b["accuracy"] / b["n"]
        ece += b["n"] / n * abs(confidence - accuracy)
        reliability.append({"bin": f"{i/10:.1f}-{(i+1)/10:.1f}", "count": b["n"],
                            "confidence_pct": round(confidence * 100, 1),
                            "accuracy_pct": round(accuracy * 100, 1)})
    return {"samples": n, "class_counts": class_counts,
            "accuracy_pct": round(correct / n * 100, 2),
            "brier_score": round(brier / n, 5), "log_loss": round(logloss / n, 5),
            "ece_pct": round(ece * 100, 2), "reliability_bins": reliability}


def _fit_temperature(records):
    best_t, best_loss = 1.0, float("inf")
    for t in TEMPERATURES:
        loss = _metrics(records, t)["log_loss"]
        if loss < best_loss:
            best_t, best_loss = t, loss
    return best_t


def _series(snapshot, symbol):
    return _bars(snapshot, symbol)


def record_and_resolve(engine, result, snapshot):
    """Persist native-timeframe candles, resolve mature forecasts and calibrate."""
    report = {}
    for symbol, item in (result.get("symbols") or {}).items():
        with closing(_connect()) as con:
            for timeframe in TIMEFRAME_MS:
                for ts, open_price, high, low, close in _bars(snapshot, symbol, timeframe):
                    con.execute(
                        "INSERT OR IGNORE INTO forecast_market_bars(symbol,timeframe,ts,open,high,low,close) VALUES(?,?,?,?,?,?,?)",
                        (symbol, timeframe, ts, open_price, high, low, close),
                    )
                con.execute(
                    """DELETE FROM forecast_market_bars
                       WHERE symbol=? AND timeframe=? AND ts NOT IN
                       (SELECT ts FROM forecast_market_bars WHERE symbol=? AND timeframe=?
                        ORDER BY ts DESC LIMIT 10000)""",
                    (symbol, timeframe, symbol, timeframe),
                )

            series_by_tf = {}
            for timeframe in TIMEFRAME_MS:
                series_by_tf[timeframe] = con.execute(
                    "SELECT ts,open,high,low,close FROM forecast_market_bars WHERE symbol=? AND timeframe=? ORDER BY ts",
                    (symbol, timeframe),
                ).fetchall()
            if not any(series_by_tf.values()):
                continue

            pending = con.execute(
                "SELECT engine,symbol,horizon,origin_ts,target_ts,origin_close,flat_threshold,probabilities,timeframe "
                "FROM forecast_calibration_ledger WHERE engine=? AND symbol=? AND outcome IS NULL",
                (engine, symbol)).fetchall()
            for e, sym, hor, origin_ts, target_ts, origin_close, threshold, raw_probs, saved_tf in pending:
                timeframe = saved_tf or DEFAULT_TIMEFRAME.get(hor, "M15")
                native_steps = HORIZON_SPECS.get(hor, {}).get(timeframe)
                rows = series_by_tf.get(timeframe, [])
                if not native_steps or not rows:
                    continue
                origin_index = next((i for i, row in enumerate(rows) if row[0] >= origin_ts), None)
                if origin_index is None:
                    continue
                future_index = origin_index + native_steps
                if future_index >= len(rows):
                    continue
                future = rows[future_index]
                actual = _classify(origin_close, future[4], threshold)
                con.execute("""UPDATE forecast_calibration_ledger SET outcome=?,resolved_ts=?
                    WHERE engine=? AND symbol=? AND horizon=? AND origin_ts=? AND outcome IS NULL""",
                    (actual, future[0], e, sym, hor, origin_ts))

            for horizon, payload in (item.get("horizons") or {}).items():
                timeframe = payload.get("timeframe") or DEFAULT_TIMEFRAME.get(horizon, "M15")
                native_steps = HORIZON_SPECS.get(horizon, {}).get(timeframe)
                rows = series_by_tf.get(timeframe, [])
                if not native_steps or not rows:
                    continue
                origin_ts = int(payload.get("as_of_ms") or item.get("as_of_ms") or rows[-1][0])
                origin = next((row for row in rows if row[0] >= origin_ts), rows[-1])
                close = float(payload.get("last_close") or item.get("last_close") or origin[4])
                ranges = [(row[2] - row[3]) / row[4] for row in rows[-20:] if row[4] > 0]
                atr = sum(ranges) / len(ranges) if ranges else 0.0001
                flat_threshold = float(payload.get("flat_threshold") or
                                       close * max(atr * math.sqrt(native_steps) * 0.12, 0.00004))
                if not math.isfinite(close) or close <= 0 or not math.isfinite(flat_threshold) or flat_threshold <= 0:
                    continue
                if engine == "statistical":
                    probs = [float(payload.get("model_probability_down_pct", 0)),
                             float(payload.get("model_probability_flat_pct", 0)),
                             float(payload.get("model_probability_up_pct", 0))]
                else:
                    probs = [float(payload.get("probability_down_pct", 0)),
                             float(payload.get("probability_flat_pct", 0)),
                             float(payload.get("probability_up_pct", 0))]
                if any(not math.isfinite(x) or x < 0 for x in probs) or sum(probs) <= 0:
                    continue
                total = sum(probs); probs = [x / total for x in probs]
                con.execute("""INSERT OR IGNORE INTO forecast_calibration_ledger
                    (engine,symbol,horizon,origin_ts,target_ts,origin_close,flat_threshold,probabilities,created_at,timeframe)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (engine, symbol, horizon, origin_ts, origin_ts + STEPS[horizon] * 900000,
                     close, flat_threshold, json.dumps(probs, separators=(",", ":")),
                     datetime.now(timezone.utc).isoformat(), timeframe))

            for horizon, payload in (item.get("horizons") or {}).items():
                rows_eval = con.execute("""SELECT probabilities,outcome FROM forecast_calibration_ledger
                    WHERE engine=? AND symbol=? AND horizon=? AND outcome IS NOT NULL
                    ORDER BY origin_ts DESC LIMIT 2000""", (engine, symbol, horizon)).fetchall()
                eval_records = [(json.loads(p), int(y)) for p, y in reversed(rows_eval)]
                counts = [sum(1 for _, y in eval_records if y == k) for k in range(3)]
                status = "COLLECTING"
                temp = 1.0
                metrics_before = _metrics(eval_records)
                test_metrics_before = None
                metrics_after = metrics_before
                if len(eval_records) >= MIN_CALIBRATION_SAMPLES and min(counts) >= MIN_PER_CLASS:
                    split = max(1, int(len(eval_records) * 0.8))
                    fit_records, test_records = eval_records[:split], eval_records[split:]
                    fit_counts = [sum(1 for _, y in fit_records if y == k) for k in range(3)]
                    if len(test_records) >= 20 and min(fit_counts) >= MIN_PER_CLASS:
                        test_metrics_before = _metrics(test_records)
                        candidate_temp = _fit_temperature(fit_records)
                        candidate_metrics = _metrics(test_records, candidate_temp)
                        improved = bool(
                            candidate_metrics and test_metrics_before
                            and candidate_metrics["log_loss"] < test_metrics_before["log_loss"] - 0.00001
                            and candidate_metrics["brier_score"] <= test_metrics_before["brier_score"] + 0.001
                        )
                        if improved:
                            temp = candidate_temp
                            metrics_after = candidate_metrics
                            status = "CALIBRATED"
                            if engine == "statistical":
                                raw = [float(payload.get("model_probability_down_pct", 0)),
                                       float(payload.get("model_probability_flat_pct", 0)),
                                       float(payload.get("model_probability_up_pct", 0))]
                                keys = ("model_probability_down_pct", "model_probability_flat_pct", "model_probability_up_pct")
                            else:
                                raw = [float(payload.get("probability_down_pct", 0)),
                                       float(payload.get("probability_flat_pct", 0)),
                                       float(payload.get("probability_up_pct", 0))]
                                keys = ("probability_down_pct", "probability_flat_pct", "probability_up_pct")
                            total = sum(raw) or 1.0
                            calibrated = _softmax_temperature([x / total for x in raw], temp)
                            for key, value in zip(keys, calibrated):
                                payload[key] = round(value * 100, 1)
                        else:
                            status = "NO_IMPROVEMENT"
                            temp = 1.0
                            metrics_after = test_metrics_before
                payload["calibration"] = status
                payload["calibration_samples"] = len(eval_records)
                payload["calibration_class_counts"] = counts
                payload["calibration_temperature"] = round(temp, 3) if status == "CALIBRATED" else None
                payload["calibration_metrics_before"] = test_metrics_before
                payload["calibration_metrics"] = metrics_after
                if status == "CALIBRATED":
                    payload["calibration_note"] = "کالیبراسیون دمایی فقط پس از بهبود معیارهای log-loss و Brier روی بخش زمانی مستقل اعمال شد."
                elif status == "NO_IMPROVEMENT":
                    payload["calibration_note"] = "آزمون مستقل بهبود کالیبراسیون را تأیید نکرد؛ احتمال خام بدون تغییر نگه داشته شد."
                else:
                    payload["calibration_note"] = f"در حال جمع‌آوری پیش‌بینی‌های زنده و نتیجه واقعی؛ برای کالیبراسیون حداقل {MIN_CALIBRATION_SAMPLES} نمونه و پوشش هر سه کلاس لازم است."
                report[f"{symbol}:{horizon}"] = {
                    "status": status, "samples": len(eval_records), "class_counts": counts,
                    "test_metrics_before": test_metrics_before, "test_metrics_after": metrics_after,
                }
            con.commit()
    result["calibration_engine"] = "online_temperature_scaling_v2_native_timeframe"
    result["calibration_status"] = "CALIBRATED" if report and all(v["status"] == "CALIBRATED" for v in report.values()) else "COLLECTING"
    result["calibration_report"] = report
    result["execution_enabled"] = False
    return result
