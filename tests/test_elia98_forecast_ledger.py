import math
import sqlite3

import pytest

from app.quant_lab.elia98.forecast_ledger import (
    list_forecasts, record_forecast, record_outcome, ledger_status,
)
from app.quant_lab.elia98.turning_point_forecast import bootstrap_path_extrema
from app.quant_lab.elia98.turning_point_labels import label_future_path_extrema, LABEL_POLICY_VERSION


def _bars(count=80):
    rows = []
    close = 1.08
    for i in range(count):
        open_price = close
        close *= math.exp(0.00002 + 0.00008 * math.sin(i / 5))
        rows.append({
            "ts": 1_700_000_000_000 + i * 300_000,
            "open": open_price,
            "high": max(open_price, close) * 1.0002,
            "low": min(open_price, close) * 0.9998,
            "close": close,
            "complete": True,
        })
    return rows


def _record(path, issued_offset=2_000):
    bars = _bars()
    frame_ms = 300_000
    horizon_steps = 12
    cutoff = bars[-1]["ts"] + frame_ms
    forecast = bootstrap_path_extrema(
        bars, horizon_steps, frame_ms=frame_ms, snapshot_id="fixture-snapshot",
        simulations=256,
    )
    return record_forecast(
        symbol="EURUSD", horizon="SCALP", timeframe="M5",
        snapshot_id="fixture-snapshot", data_cutoff_ts_ms=cutoff,
        data_received_at_ms=cutoff + 1_000, bars=bars, forecast=forecast,
        horizon_steps=horizon_steps, frame_ms=frame_ms,
        issued_at_ms=cutoff + issued_offset, path=str(path),
    )


def test_forecast_ledger_records_and_lists_immutable_forecast(tmp_path):
    db = tmp_path / "elia98.sqlite3"
    result = _record(db)
    assert result["state"] == "RECORDED"
    assert result["immutable"] is True
    listed = list_forecasts(path=str(db))
    assert listed["count"] == 1
    assert listed["items"][0]["forecast_id"] == result["forecast_id"]
    assert listed["items"][0]["data_sha256"]
    assert len(listed["items"][0]["model_code_sha256"]) == 64
    assert listed["items"][0]["execution_enabled"] is False
    assert ledger_status(path=str(db))["forecast_count"] == 1


def test_forecast_ledger_is_idempotent_for_same_frozen_payload(tmp_path):
    db = tmp_path / "elia98.sqlite3"
    first = _record(db)
    second = _record(db, issued_offset=9_000)
    assert first["forecast_id"] == second["forecast_id"]
    assert second["state"] == "ALREADY_RECORDED"


def test_forecast_row_cannot_be_updated_or_deleted(tmp_path):
    db = tmp_path / "elia98.sqlite3"
    result = _record(db)
    con = sqlite3.connect(db)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="ELIA98_FORECAST_RECORD_IMMUTABLE"):
            con.execute("UPDATE elia98_forecast_records SET snapshot_id='tampered'")
        with pytest.raises(sqlite3.IntegrityError, match="ELIA98_FORECAST_RECORD_IMMUTABLE"):
            con.execute("DELETE FROM elia98_forecast_records WHERE forecast_id=?",
                        (result["forecast_id"],))
    finally:
        con.close()


def _future_bars(origin, count=12):
    rows = []
    close = 1.085
    for i in range(count):
        open_price = close
        close *= math.exp(0.00003 * math.cos(i / 3))
        rows.append({
            "ts": origin + i * 300_000,
            "open": open_price,
            "high": max(open_price, close) * (1.00015 + i * 0.000001),
            "low": min(open_price, close) * (0.99985 - i * 0.000001),
            "close": close,
            "complete": True,
        })
    return rows


def test_outcome_requires_future_window_to_close_and_is_append_only(tmp_path):
    db = tmp_path / "elia98.sqlite3"
    result = _record(db)
    history = _bars()
    origin = history[-1]["ts"] + 300_000
    future = _future_bars(origin)
    observed = future[-1]["ts"] + 300_000
    outcome = label_future_path_extrema(
        future, forecast_origin_close_ts_ms=origin, horizon_steps=12,
        frame_ms=300_000, observed_through_ts_ms=observed,
    )
    with pytest.raises(ValueError, match="FUTURE_WINDOW_NOT_CLOSED"):
        record_outcome(
            forecast_id=result["forecast_id"], observed_through_ts_ms=observed - 1,
            label_policy_version=LABEL_POLICY_VERSION, outcome=outcome, path=str(db),
        )
    saved = record_outcome(
        forecast_id=result["forecast_id"], observed_through_ts_ms=observed,
        label_policy_version=LABEL_POLICY_VERSION, outcome=outcome, path=str(db),
    )
    repeated = record_outcome(
        forecast_id=result["forecast_id"], observed_through_ts_ms=observed,
        label_policy_version=LABEL_POLICY_VERSION, outcome=outcome, path=str(db),
    )
    assert saved["state"] == "OUTCOME_RECORDED"
    assert repeated["state"] == "ALREADY_RECORDED"
    assert ledger_status(path=str(db))["outcome_count"] == 1



def test_forecast_record_rejects_gapped_history_and_wrong_cutoff(tmp_path):
    bars = _bars()
    frame_ms = 300_000
    cutoff = bars[-1]["ts"] + frame_ms
    forecast = bootstrap_path_extrema(bars, 12, frame_ms=frame_ms, snapshot_id="fixture", simulations=256)
    broken = [dict(bar) for bar in bars]
    broken[25]["ts"] += 1
    with pytest.raises(ValueError, match="FORECAST_INPUT_BARS_NOT_CONTIGUOUS"):
        record_forecast(
            symbol="EURUSD", horizon="SCALP", timeframe="M5", snapshot_id="fixture",
            data_cutoff_ts_ms=cutoff, data_received_at_ms=cutoff + 1000,
            bars=broken, forecast=forecast, horizon_steps=12, frame_ms=frame_ms,
            path=str(tmp_path / "bad-gap.sqlite3"),
        )
    with pytest.raises(ValueError, match="DATA_CUTOFF_DOES_NOT_MATCH_LAST_CLOSED_BAR"):
        record_forecast(
            symbol="EURUSD", horizon="SCALP", timeframe="M5", snapshot_id="fixture",
            data_cutoff_ts_ms=cutoff + frame_ms, data_received_at_ms=cutoff + frame_ms + 1000,
            bars=bars, forecast=forecast, horizon_steps=12, frame_ms=frame_ms,
            path=str(tmp_path / "bad-cutoff.sqlite3"),
        )


def test_forecast_record_rejects_non_monotonic_quantiles(tmp_path):
    bars = _bars()
    frame_ms = 300_000
    cutoff = bars[-1]["ts"] + frame_ms
    forecast = bootstrap_path_extrema(bars, 12, frame_ms=frame_ms, snapshot_id="fixture", simulations=256)
    forecast["future_high"]["price_quantiles"]["q50"] = forecast["future_high"]["price_quantiles"]["q05"] - 0.001
    with pytest.raises(ValueError, match="FORECAST_QUANTILES_NOT_MONOTONIC"):
        record_forecast(
            symbol="EURUSD", horizon="SCALP", timeframe="M5", snapshot_id="fixture",
            data_cutoff_ts_ms=cutoff, data_received_at_ms=cutoff + 1000,
            bars=bars, forecast=forecast, horizon_steps=12, frame_ms=frame_ms,
            path=str(tmp_path / "bad-quantiles.sqlite3"),
        )


def test_outcome_rejects_tampered_label_and_ledger_exposes_errors(tmp_path):
    db = tmp_path / "elia98.sqlite3"
    result = _record(db)
    origin = _bars()[-1]["ts"] + 300_000
    future = _future_bars(origin)
    observed = future[-1]["ts"] + 300_000
    outcome = label_future_path_extrema(
        future, forecast_origin_close_ts_ms=origin, horizon_steps=12,
        frame_ms=300_000, observed_through_ts_ms=observed,
    )
    tampered = dict(outcome)
    tampered["future_high"] = dict(outcome["future_high"])
    tampered["future_high"]["price"] += 0.01
    with pytest.raises(ValueError, match="OUTCOME_LABEL_DOES_NOT_MATCH_SOURCE_FUTURE_BARS"):
        record_outcome(
            forecast_id=result["forecast_id"], observed_through_ts_ms=observed,
            label_policy_version=LABEL_POLICY_VERSION, outcome=tampered, path=str(db),
        )
    record_outcome(
        forecast_id=result["forecast_id"], observed_through_ts_ms=observed,
        label_policy_version=LABEL_POLICY_VERSION, outcome=outcome, path=str(db),
    )
    item = list_forecasts(path=str(db))["items"][0]
    assert item["result_validation"]["status"] == "SINGLE_RECORD_ERROR_COMPUTED"
    assert item["result_validation"]["predictive_skill_status"] == "NOT_ESTABLISHED"
    assert item["result_validation"]["metrics"]["future_high"]["absolute_price_error"] >= 0
    assert item["result_validation"]["metrics"]["future_high"]["mean_pinball_loss"] >= 0
    assert item["result_validation"]["metrics"]["future_low"]["absolute_time_error_bars"] >= 0



def test_forecast_record_rejects_output_not_reproducible_from_frozen_inputs(tmp_path):
    bars = _bars()
    frame_ms = 300_000
    cutoff = bars[-1]["ts"] + frame_ms
    forecast = bootstrap_path_extrema(bars, 12, frame_ms=frame_ms, snapshot_id="fixture", simulations=256)
    forecast["assumptions"] = ["tampered assumption"]
    with pytest.raises(ValueError, match="FORECAST_OUTPUT_NOT_REPRODUCIBLE_FROM_FROZEN_INPUTS"):
        record_forecast(
            symbol="EURUSD", horizon="SCALP", timeframe="M5", snapshot_id="fixture",
            data_cutoff_ts_ms=cutoff, data_received_at_ms=cutoff + 1000,
            bars=bars, forecast=forecast, horizon_steps=12, frame_ms=frame_ms,
            path=str(tmp_path / "tampered-output.sqlite3"),
        )
