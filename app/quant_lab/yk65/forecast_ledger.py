"""Append-only YK65 forecast ledger, isolated from ELIA QUANT signal state.

Forecast rows are immutable. Outcomes are separate append-only records and are
created only after the registered future window has closed. This module never
places orders or writes to ELIA QUANT source caches.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from .turning_point_labels import label_future_path_extrema
from .turning_point_forecast import _validate_bars, bootstrap_path_extrema

MODEL_ID = "EMPIRICAL_BOOTSTRAP_OHLC_PATH_EXTREMA_V1"
MODEL_SOURCE_PATH = Path(__file__).with_name("turning_point_forecast.py")
LEDGER_SCHEMA_VERSION = "1"


def _db_path(path: str | None = None) -> str:
    if path:
        return path
    configured = os.environ.get("FX_APP_DB_PATH", "").strip()
    if configured:
        return configured
    return str(Path(__file__).resolve().parents[3] / "data" / "fx_app_history.sqlite3")


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _connect(path: str | None = None) -> sqlite3.Connection:
    db = _db_path(path)
    if db != ":memory:":
        Path(db).expanduser().parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=15000")
    con.executescript("""
    CREATE TABLE IF NOT EXISTS yk65_forecast_records (
      forecast_id TEXT PRIMARY KEY,
      issued_at_ms INTEGER NOT NULL,
      symbol TEXT NOT NULL,
      horizon TEXT NOT NULL,
      timeframe TEXT NOT NULL,
      snapshot_id TEXT NOT NULL,
      data_cutoff_ts_ms INTEGER NOT NULL,
      data_received_at_ms INTEGER NOT NULL,
      horizon_steps INTEGER NOT NULL,
      frame_ms INTEGER NOT NULL,
      model_id TEXT NOT NULL,
      model_version TEXT NOT NULL,
      model_code_sha256 TEXT NOT NULL,
      config_json TEXT NOT NULL,
      data_sha256 TEXT NOT NULL,
      forecast_json TEXT NOT NULL,
      record_sha256 TEXT NOT NULL UNIQUE,
      schema_version TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_yk65_forecasts_symbol_issued
      ON yk65_forecast_records(symbol, issued_at_ms);
    CREATE TABLE IF NOT EXISTS yk65_forecast_outcomes (
      outcome_id TEXT PRIMARY KEY,
      forecast_id TEXT NOT NULL UNIQUE
        REFERENCES yk65_forecast_records(forecast_id),
      observed_through_ts_ms INTEGER NOT NULL,
      label_policy_version TEXT NOT NULL,
      outcome_json TEXT NOT NULL,
      outcome_sha256 TEXT NOT NULL UNIQUE,
      recorded_at_ms INTEGER NOT NULL
    );
    CREATE TRIGGER IF NOT EXISTS yk65_forecast_no_update
    BEFORE UPDATE ON yk65_forecast_records
    BEGIN SELECT RAISE(ABORT, 'YK65_FORECAST_RECORD_IMMUTABLE'); END;
    CREATE TRIGGER IF NOT EXISTS yk65_forecast_no_delete
    BEFORE DELETE ON yk65_forecast_records
    BEGIN SELECT RAISE(ABORT, 'YK65_FORECAST_RECORD_IMMUTABLE'); END;
    CREATE TRIGGER IF NOT EXISTS yk65_outcome_no_update
    BEFORE UPDATE ON yk65_forecast_outcomes
    BEGIN SELECT RAISE(ABORT, 'YK65_OUTCOME_RECORD_IMMUTABLE'); END;
    CREATE TRIGGER IF NOT EXISTS yk65_outcome_no_delete
    BEFORE DELETE ON yk65_forecast_outcomes
    BEGIN SELECT RAISE(ABORT, 'YK65_OUTCOME_RECORD_IMMUTABLE'); END;
    """)
    columns = {row[1] for row in con.execute("PRAGMA table_info(yk65_forecast_records)").fetchall()}
    if "model_code_sha256" not in columns:
        con.execute("ALTER TABLE yk65_forecast_records ADD COLUMN model_code_sha256 TEXT NOT NULL DEFAULT ''")
    return con



def _validate_forecast_record_inputs(*, bars, forecast, data_cutoff_ts_ms, horizon_steps, frame_ms):
    clean = _validate_bars(bars, frame_ms)
    if len(clean) != len(bars):
        raise ValueError("FORECAST_INPUT_BAR_COUNT_MISMATCH")
    for index, bar in enumerate(bars):
        if bar.get("complete") is False:
            raise ValueError("FORECAST_INPUT_CONTAINS_UNCLOSED_BAR")
        if index and bar["ts"] != bars[index - 1]["ts"] + frame_ms:
            raise ValueError("FORECAST_INPUT_BARS_NOT_CONTIGUOUS")
    expected_cutoff = clean[-1]["ts"] + frame_ms
    if data_cutoff_ts_ms != expected_cutoff:
        raise ValueError("DATA_CUTOFF_DOES_NOT_MATCH_LAST_CLOSED_BAR")
    if forecast.get("forecast_origin_close_ts_ms") != expected_cutoff:
        raise ValueError("FORECAST_ORIGIN_DATA_CUTOFF_MISMATCH")
    if forecast.get("horizon_steps") != horizon_steps:
        raise ValueError("FORECAST_HORIZON_MISMATCH")
    if forecast.get("probability_claim") is not False:
        raise ValueError("UNSUPPORTED_PROBABILITY_CLAIM")
    for key in ("future_high", "future_low"):
        section = forecast.get(key)
        if not isinstance(section, dict):
            raise ValueError("FORECAST_EXTREMA_DISTRIBUTION_REQUIRED")
        prices = section.get("price_quantiles")
        times = section.get("time_to_extreme_bars_quantiles")
        events = section.get("estimated_event_time_ms_quantiles")
        if not isinstance(prices, dict) or not isinstance(times, dict) or not isinstance(events, dict):
            raise ValueError("FORECAST_QUANTILE_FIELDS_REQUIRED")
        price_values, time_values = [], []
        for quantile in ("q05", "q25", "q50", "q75", "q95"):
            price, step, event_time = prices.get(quantile), times.get(quantile), events.get(quantile)
            if not isinstance(price, (int, float)) or isinstance(price, bool) or not math.isfinite(price) or price <= 0:
                raise ValueError("INVALID_FORECAST_PRICE_QUANTILE")
            if not isinstance(step, (int, float)) or isinstance(step, bool) or not math.isfinite(step) or step < 1 or step > horizon_steps:
                raise ValueError("INVALID_FORECAST_TIME_QUANTILE")
            if not isinstance(event_time, int) or isinstance(event_time, bool):
                raise ValueError("INVALID_FORECAST_EVENT_TIME_QUANTILE")
            expected_event_time = expected_cutoff + int(round(float(step) * frame_ms))
            if event_time != expected_event_time:
                raise ValueError("FORECAST_EVENT_TIME_QUANTILE_MISMATCH")
            price_values.append(float(price))
            time_values.append(float(step))
        if price_values != sorted(price_values) or time_values != sorted(time_values):
            raise ValueError("FORECAST_QUANTILES_NOT_MONOTONIC")
    if forecast["future_high"]["price_quantiles"]["q50"] < forecast["future_low"]["price_quantiles"]["q50"]:
        raise ValueError("FUTURE_HIGH_BELOW_FUTURE_LOW_AT_MEDIAN")
    checkpoints = forecast.get("checkpoint_points_A_to_F")
    if not isinstance(checkpoints, list) or len(checkpoints) != 6:
        raise ValueError("YK65_A_TO_F_CHECKPOINTS_REQUIRED")
    if [point.get("point_id") for point in checkpoints] != list("ABCDEF"):
        raise ValueError("YK65_CHECKPOINT_IDENTITY_INVALID")
    seen_steps = []
    for index, point in enumerate(checkpoints):
        expected_role = "CURRENT_PRICE_REFERENCE" if index == 0 else "CHRONOLOGICAL_FORECAST_WAYPOINT"
        if point.get("point_role") != expected_role:
            raise ValueError("YK65_CHECKPOINT_ROLE_INVALID")
        step = point.get("step")
        if not isinstance(step, int) or isinstance(step, bool) or (step != 0 if index == 0 else not 1 <= step <= horizon_steps):
            raise ValueError("YK65_CHECKPOINT_STEP_INVALID")
        expected_time = expected_cutoff if index == 0 else expected_cutoff + (step - 1) * frame_ms
        if point.get("event_time_ms") != expected_time:
            raise ValueError("YK65_CHECKPOINT_TIME_MISMATCH")
        prices = point.get("price_quantiles")
        if not isinstance(prices, dict):
            raise ValueError("YK65_CHECKPOINT_PRICE_QUANTILES_REQUIRED")
        values = [prices.get(q) for q in ("q05", "q25", "q50", "q75", "q95")]
        if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0 for v in values):
            raise ValueError("YK65_CHECKPOINT_PRICE_INVALID")
        if values != sorted(values):
            raise ValueError("YK65_CHECKPOINT_QUANTILES_NOT_MONOTONIC")
        if index == 0 and any(value != float(clean[-1]["close"]) for value in values):
            raise ValueError("YK65_CURRENT_PRICE_REFERENCE_MISMATCH")
        seen_steps.append(step)
    if seen_steps[0] != 0 or seen_steps[1:] != sorted(set(seen_steps[1:])):
        raise ValueError("YK65_CHECKPOINTS_NOT_CHRONOLOGICAL")


def _evaluate_forecast_against_outcome(forecast, outcome):
    result = {}
    for dimension in ("future_high", "future_low"):
        predicted, realized = forecast[dimension], outcome[dimension]
        quantiles = predicted["price_quantiles"]
        actual_price, median_price = float(realized["price"]), float(quantiles["q50"])
        median_step, actual_step = float(predicted["time_to_extreme_bars_quantiles"]["q50"]), int(realized["bar_index"])
        quantile_losses = {}
        for quantile_key, probability in (("q05", 0.05), ("q25", 0.25), ("q50", 0.50), ("q75", 0.75), ("q95", 0.95)):
            error = actual_price - float(quantiles[quantile_key])
            quantile_losses[quantile_key] = max(probability * error, (probability - 1.0) * error)
        result[dimension] = {
            "realized_price": actual_price,
            "predicted_price_q50": median_price,
            "signed_price_error": actual_price - median_price,
            "absolute_price_error": abs(actual_price - median_price),
            "absolute_price_error_pips": abs(actual_price - median_price) / 0.0001,
            "pinball_loss_by_quantile": quantile_losses,
            "mean_pinball_loss": sum(quantile_losses.values()) / len(quantile_losses),
            "q05_q95_interval_covered": float(quantiles["q05"]) <= actual_price <= float(quantiles["q95"]),
            "realized_time_bar": actual_step,
            "predicted_time_q50_bar": median_step,
            "absolute_time_error_bars": abs(actual_step - median_step),
        }
    checkpoint_validation = []
    realized_bars = outcome.get("source_future_bars") or []
    for point in forecast.get("checkpoint_points_A_to_F", []):
        step = int(point["step"])
        if step > 0 and step <= len(realized_bars):
            realized_bar = realized_bars[step - 1]
            realized_close = float(realized_bar["close"])
            median = float(point["price_quantiles"]["q50"])
            checkpoint_validation.append({
                "point_id": point["point_id"],
                "forecast_step": step,
                "forecast_event_time_ms": int(point["event_time_ms"]),
                "realized_bar_open_ts_ms": int(realized_bar["ts"]),
                "realized_close": realized_close,
                "predicted_close_q50": median,
                "signed_price_error": realized_close - median,
                "absolute_price_error": abs(realized_close - median),
                "absolute_price_error_pips": abs(realized_close - median) / 0.0001,
            })
    return {
        "status": "SINGLE_RECORD_ERROR_COMPUTED",
        "checkpoint_validation_A_to_F": checkpoint_validation,
        "metrics": result,
        "calibration_status": "NOT_ESTABLISHED_SINGLE_RECORD",
        "predictive_skill_status": "NOT_ESTABLISHED",
        "economic_status": "NOT_TESTED",
        "interpretation": "Descriptive error for one forecast only; no aggregate skill claim.",
    }


def _validate_stored_outcome(*, outcome, row, observed_through_ts_ms, label_policy_version):
    if not isinstance(outcome.get("source_future_bars"), list):
        raise ValueError("OUTCOME_SOURCE_FUTURE_BARS_REQUIRED")
    if label_policy_version != "FUTURE_PATH_EXTREMA_V1" or outcome.get("label_policy_version") != label_policy_version:
        raise ValueError("LABEL_POLICY_VERSION_MISMATCH")
    recomputed = label_future_path_extrema(
        outcome["source_future_bars"],
        forecast_origin_close_ts_ms=row["data_cutoff_ts_ms"],
        horizon_steps=row["horizon_steps"],
        frame_ms=row["frame_ms"],
        observed_through_ts_ms=observed_through_ts_ms,
    )
    if _canonical(recomputed) != _canonical(outcome):
        raise ValueError("OUTCOME_LABEL_DOES_NOT_MATCH_SOURCE_FUTURE_BARS")


def record_forecast(
    *,
    symbol: str,
    horizon: str,
    timeframe: str,
    snapshot_id: str,
    data_cutoff_ts_ms: int,
    data_received_at_ms: int,
    bars: list[dict[str, Any]],
    forecast: dict[str, Any],
    horizon_steps: int,
    frame_ms: int,
    model_version: str = "1.0.0-research-baseline",
    config: dict[str, Any] | None = None,
    issued_at_ms: int | None = None,
    path: str | None = None,
) -> dict[str, Any]:
    """Persist one point-in-time forecast once; identical records are idempotent."""
    symbol = str(symbol).upper()
    allowed_frames = {"SCALP": ("M5", 300_000), "SWING": ("H1", 3_600_000), "MULTI_DAY": ("H4", 14_400_000)}
    if symbol not in {"EURUSD", "GBPUSD"}:
        raise ValueError("UNSUPPORTED_YK65_SYMBOL")
    expected = allowed_frames.get(horizon)
    if expected is None or timeframe != expected[0] or frame_ms != expected[1]:
        raise ValueError("YK65_HORIZON_TIMEFRAME_MISMATCH")
    if not isinstance(snapshot_id, str) or not snapshot_id.strip():
        raise ValueError("SNAPSHOT_ID_REQUIRED")
    for value, code in (
        (data_cutoff_ts_ms, "DATA_CUTOFF_REQUIRED"),
        (data_received_at_ms, "DATA_RECEIPT_TIME_REQUIRED"),
        (horizon_steps, "HORIZON_STEPS_REQUIRED"),
        (frame_ms, "FRAME_DURATION_REQUIRED"),
    ):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(code)
    if data_cutoff_ts_ms > data_received_at_ms:
        raise ValueError("DATA_CUTOFF_AFTER_DATA_RECEIPT")
    if not isinstance(bars, list) or len(bars) < 41:
        raise ValueError("FORECAST_INPUT_BARS_REQUIRED")
    if not isinstance(forecast, dict) or forecast.get("model") != MODEL_ID:
        raise ValueError("UNSUPPORTED_FORECAST_MODEL")
    if forecast.get("calibration_status") != "NOT_CALIBRATED":
        raise ValueError("UNEXPECTED_CALIBRATION_STATUS")
    if forecast.get("execution_enabled") is not False:
        raise ValueError("EXECUTION_MUST_REMAIN_DISABLED")
    _validate_forecast_record_inputs(bars=bars, forecast=forecast, data_cutoff_ts_ms=data_cutoff_ts_ms, horizon_steps=horizon_steps, frame_ms=frame_ms)
    recomputed_forecast = bootstrap_path_extrema(
        bars, horizon_steps, frame_ms=frame_ms,
        snapshot_id=snapshot_id, simulations=int(forecast.get("simulation_count", 0)),
    )
    if _canonical(recomputed_forecast) != _canonical(forecast):
        raise ValueError("FORECAST_OUTPUT_NOT_REPRODUCIBLE_FROM_FROZEN_INPUTS")
    issued = int(issued_at_ms if issued_at_ms is not None else time.time() * 1000)
    if issued < data_received_at_ms:
        raise ValueError("ISSUED_BEFORE_DATA_RECEIPT")
    cfg = {
        "simulations": int(forecast.get("simulation_count", 0)),
        "horizon_steps": horizon_steps,
        "frame_ms": frame_ms,
        **(config or {}),
    }
    if cfg["simulations"] < 128:
        raise ValueError("BOOTSTRAP_SIMULATION_COUNT_INVALID")
    data_hash = _sha256(bars)
    model_code_hash = hashlib.sha256(MODEL_SOURCE_PATH.read_bytes()).hexdigest()
    seed_hash = forecast.get("simulation_seed_sha256")
    if not isinstance(seed_hash, str) or len(seed_hash) != 64 or any(ch not in "0123456789abcdef" for ch in seed_hash.lower()):
        raise ValueError("BOOTSTRAP_SEED_FINGERPRINT_REQUIRED")
    forecast_payload = {
        "model_id": MODEL_ID,
        "model_version": model_version,
        "model_code_sha256": model_code_hash,
        "simulation_seed_sha256": seed_hash,
        "symbol": symbol,
        "horizon": horizon,
        "timeframe": timeframe,
        "snapshot_id": snapshot_id,
        "data_cutoff_ts_ms": data_cutoff_ts_ms,
        "data_received_at_ms": data_received_at_ms,
        "data_sha256": data_hash,
        "horizon_steps": horizon_steps,
        "frame_ms": frame_ms,
        "config": cfg,
        "forecast": forecast,
        "scientific_status": "RESEARCH_BASELINE_NOT_VALIDATED",
        "execution_enabled": False,
    }
    record_hash = _sha256(forecast_payload)
    forecast_id = record_hash[:32]
    con = _connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        existing = con.execute(
            "SELECT forecast_id, record_sha256 FROM yk65_forecast_records WHERE record_sha256=?",
            (record_hash,),
        ).fetchone()
        if existing:
            con.commit()
            return {"state": "ALREADY_RECORDED", "forecast_id": existing["forecast_id"],
                    "record_sha256": existing["record_sha256"], "immutable": True}
        con.execute(
            """INSERT INTO yk65_forecast_records(
              forecast_id,issued_at_ms,symbol,horizon,timeframe,snapshot_id,
              data_cutoff_ts_ms,data_received_at_ms,horizon_steps,frame_ms,
              model_id,model_version,model_code_sha256,config_json,data_sha256,forecast_json,
              record_sha256,schema_version)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (forecast_id, issued, symbol, horizon, timeframe, snapshot_id,
             data_cutoff_ts_ms, data_received_at_ms, horizon_steps, frame_ms,
             MODEL_ID, model_version, model_code_hash, _canonical(cfg).decode(), data_hash,
             _canonical(forecast).decode(), record_hash, LEDGER_SCHEMA_VERSION),
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"state": "RECORDED", "forecast_id": forecast_id,
            "record_sha256": record_hash, "data_sha256": data_hash,
            "issued_at_ms": issued, "immutable": True}


def list_forecasts(*, limit: int = 50, symbol: str | None = None,
                   path: str | None = None) -> dict[str, Any]:
    if not isinstance(limit, int) or isinstance(limit, bool):
        raise ValueError("INVALID_LIMIT")
    limit = max(1, min(limit, 200))
    if symbol is not None:
        symbol = str(symbol).upper()
        if symbol not in {"EURUSD", "GBPUSD"}:
            raise ValueError("UNSUPPORTED_YK65_SYMBOL")
    con = _connect(path)
    try:
        rows = con.execute(
            """SELECT f.forecast_id,f.issued_at_ms,f.symbol,f.horizon,f.timeframe,f.snapshot_id,
               f.data_cutoff_ts_ms,f.data_received_at_ms,f.horizon_steps,f.frame_ms,
               f.model_id,f.model_version,f.model_code_sha256,f.config_json,f.data_sha256,f.forecast_json,
               f.record_sha256,f.schema_version,o.outcome_json,o.outcome_sha256,o.observed_through_ts_ms
               FROM yk65_forecast_records f
               LEFT JOIN yk65_forecast_outcomes o ON o.forecast_id=f.forecast_id
               WHERE (? IS NULL OR f.symbol=?)
               ORDER BY f.issued_at_ms DESC LIMIT ?""",
            (symbol, symbol, limit),
        ).fetchall()
    finally:
        con.close()
    items = []
    for row in rows:
        item = dict(row)
        item["config"] = json.loads(item.pop("config_json"))
        item["forecast"] = json.loads(item.pop("forecast_json"))
        outcome_json = item.pop("outcome_json")
        item["outcome"] = json.loads(outcome_json) if outcome_json else None
        item["outcome_sha256"] = item.pop("outcome_sha256")
        item["observed_through_ts_ms"] = item.pop("observed_through_ts_ms")
        item["result_validation"] = (
            _evaluate_forecast_against_outcome(item["forecast"], item["outcome"])
            if item["outcome"] else {"status": "AWAITING_FUTURE_WINDOW", "predictive_skill_status": "NOT_ESTABLISHED"}
        )
        item["immutable"] = True
        item["scientific_status"] = "RESEARCH_BASELINE_NOT_VALIDATED"
        item["execution_enabled"] = False
        items.append(item)
    return {"items": items, "count": len(items), "persistent": True,
            "append_only": True, "execution_enabled": False}


def record_outcome(
    *, forecast_id: str, observed_through_ts_ms: int,
    label_policy_version: str, outcome: dict[str, Any],
    recorded_at_ms: int | None = None, path: str | None = None,
) -> dict[str, Any]:
    """Append a post-window outcome; never alter the original forecast."""
    if not isinstance(forecast_id, str) or not forecast_id:
        raise ValueError("FORECAST_ID_REQUIRED")
    if not isinstance(observed_through_ts_ms, int) or isinstance(observed_through_ts_ms, bool):
        raise ValueError("OBSERVATION_END_REQUIRED")
    if not isinstance(label_policy_version, str) or not label_policy_version.strip():
        raise ValueError("LABEL_POLICY_VERSION_REQUIRED")
    if not isinstance(outcome, dict):
        raise ValueError("OUTCOME_OBJECT_REQUIRED")
    con = _connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT data_cutoff_ts_ms,horizon_steps,frame_ms FROM yk65_forecast_records WHERE forecast_id=?",
            (forecast_id,),
        ).fetchone()
        if not row:
            raise ValueError("FORECAST_NOT_FOUND")
        _validate_stored_outcome(outcome=outcome, row=row, observed_through_ts_ms=observed_through_ts_ms, label_policy_version=label_policy_version)
        body = {
            "forecast_id": forecast_id,
            "observed_through_ts_ms": observed_through_ts_ms,
            "label_policy_version": label_policy_version,
            "outcome": outcome,
        }
        digest = _sha256(body)
        existing = con.execute(
            "SELECT outcome_id,outcome_sha256 FROM yk65_forecast_outcomes WHERE forecast_id=?",
            (forecast_id,),
        ).fetchone()
        if existing:
            if existing["outcome_sha256"] != digest:
                raise ValueError("OUTCOME_ALREADY_RECORDED_DIFFERENT_PAYLOAD")
            con.commit()
            return {"state": "ALREADY_RECORDED", "outcome_id": existing["outcome_id"],
                    "outcome_sha256": digest, "immutable": True}
        outcome_id = digest[:32]
        con.execute(
            """INSERT INTO yk65_forecast_outcomes(
              outcome_id,forecast_id,observed_through_ts_ms,label_policy_version,
              outcome_json,outcome_sha256,recorded_at_ms)
              VALUES(?,?,?,?,?,?,?)""",
            (outcome_id, forecast_id, observed_through_ts_ms,
             label_policy_version, _canonical(outcome).decode(), digest,
             int(recorded_at_ms if recorded_at_ms is not None else time.time() * 1000)),
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"state": "OUTCOME_RECORDED", "outcome_id": outcome_id,
            "outcome_sha256": digest, "immutable": True}


def ledger_status(path: str | None = None) -> dict[str, Any]:
    con = _connect(path)
    try:
        forecasts = int(con.execute("SELECT COUNT(*) FROM yk65_forecast_records").fetchone()[0])
        outcomes = int(con.execute("SELECT COUNT(*) FROM yk65_forecast_outcomes").fetchone()[0])
    finally:
        con.close()
    return {"forecast_count": forecasts, "outcome_count": outcomes,
            "persistent": True, "append_only": True,
            "forecast_rows_mutable": False, "outcome_rows_mutable": False,
            "execution_enabled": False}
