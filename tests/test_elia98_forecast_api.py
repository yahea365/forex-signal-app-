import math

from fastapi import HTTPException

from app.quant_lab.elia98 import router
from app.quant_lab.elia98.forecast_ledger import record_forecast, list_forecasts
from app.quant_lab.elia98.turning_point_forecast import bootstrap_path_extrema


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


def test_first_slice_endpoint_freezes_shared_read_only_snapshot(monkeypatch, tmp_path):
    bars = _bars()
    cutoff = bars[-1]["ts"] + 300_000
    snapshot = {
        "data_valid": False,
        "provider": "ELIA_QUANT_SHARED_READ_ONLY",
        "snapshot_id": "quant-cache-test-v1",
        "received_at_ms": cutoff + 5_000,
        "bars": {"EURUSD": {"M5": bars}},
    }
    monkeypatch.setattr(router, "_shared_quant_snapshot", lambda: (snapshot, {
        "state": "PARTIAL", "provider": "ELIA_QUANT_SHARED_READ_ONLY",
        "quotes": {"EURUSD": {"state": "FRESH"}},
    }))
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "elia98.sqlite3"))

    result = router.elia98_create_first_slice_forecast()

    assert result["state"] == "RECORDED"
    assert result["forecast"]["model"] == "EMPIRICAL_BOOTSTRAP_OHLC_PATH_EXTREMA_V1"
    assert result["forecast_record"]["immutable"] is True
    assert result["market_data"]["read_only"] is True
    assert result["execution_enabled"] is False
    assert router.elia98_forecast_ledger()["count"] == 1


def test_first_slice_endpoint_fails_closed_when_shared_data_not_ready(monkeypatch):
    monkeypatch.setattr(router, "_shared_quant_snapshot", lambda: (None, {"state": "WAIT"}))
    try:
        router.elia98_create_first_slice_forecast()
    except HTTPException as exc:
        assert exc.status_code == 503
        assert exc.detail == "ELIA_QUANT_SHARED_MARKET_DATA_NOT_READY"
    else:
        raise AssertionError("Expected fail-closed 503 response")



def test_validate_endpoint_records_future_outcome_from_shared_bars(monkeypatch, tmp_path):
    history = _bars(80)
    origin = history[-1]["ts"] + 300_000
    future = []
    close = history[-1]["close"]
    for index in range(12):
        open_price = close
        close *= 1.00003 if index % 2 == 0 else 0.99997
        future.append({
            "ts": origin + index * 300_000,
            "open": open_price,
            "high": max(open_price, close) * 1.0002,
            "low": min(open_price, close) * 0.9998,
            "close": close,
            "complete": True,
        })
    db = tmp_path / "elia98.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db))
    forecast = bootstrap_path_extrema(
        history, 12, frame_ms=300_000, snapshot_id="snapshot-before", simulations=256,
    )
    saved = record_forecast(
        symbol="EURUSD", horizon="SCALP", timeframe="M5",
        snapshot_id="snapshot-before", data_cutoff_ts_ms=origin,
        data_received_at_ms=origin + 1000, bars=history, forecast=forecast,
        horizon_steps=12, frame_ms=300_000, issued_at_ms=origin + 2000,
    )
    all_bars = history + future
    snapshot = {
        "provider": "ELIA_QUANT_SHARED_READ_ONLY",
        "snapshot_id": "snapshot-after",
        "received_at_ms": future[-1]["ts"] + 300_000,
        "bars": {"EURUSD": {"M5": all_bars}},
    }
    monkeypatch.setattr(router, "_shared_quant_snapshot", lambda: (snapshot, {
        "state": "READY", "quotes": {"EURUSD": {"state": "FRESH"}},
    }))

    result = router.elia98_validate_forecast_outcome(saved["forecast_id"])

    assert result["state"] == "OUTCOME_RECORDED"
    assert result["result_validation"]["status"] == "SINGLE_RECORD_ERROR_COMPUTED"
    ledger = list_forecasts(path=str(db))
    assert ledger["items"][0]["outcome"] is not None
    assert ledger["items"][0]["result_validation"]["predictive_skill_status"] == "NOT_ESTABLISHED"


def test_validate_endpoint_waits_until_future_horizon_is_closed(monkeypatch, tmp_path):
    history = _bars(80)
    origin = history[-1]["ts"] + 300_000
    db = tmp_path / "elia98.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db))
    forecast = bootstrap_path_extrema(
        history, 12, frame_ms=300_000, snapshot_id="snapshot-before", simulations=256,
    )
    saved = record_forecast(
        symbol="EURUSD", horizon="SCALP", timeframe="M5",
        snapshot_id="snapshot-before", data_cutoff_ts_ms=origin,
        data_received_at_ms=origin + 1000, bars=history, forecast=forecast,
        horizon_steps=12, frame_ms=300_000, issued_at_ms=origin + 2000,
    )
    partial = _bars(80)
    partial = partial + [{
        "ts": origin, "open": 1.08, "high": 1.081, "low": 1.079,
        "close": 1.0805, "complete": True,
    }]
    snapshot = {
        "provider": "ELIA_QUANT_SHARED_READ_ONLY",
        "snapshot_id": "snapshot-partial",
        "received_at_ms": origin + 300_000,
        "bars": {"EURUSD": {"M5": partial}},
    }
    monkeypatch.setattr(router, "_shared_quant_snapshot", lambda: (snapshot, {
        "state": "READY", "quotes": {},
    }))
    try:
        router.elia98_validate_forecast_outcome(saved["forecast_id"])
    except HTTPException as exc:
        assert exc.status_code == 409
        assert exc.detail == "FUTURE_WINDOW_INCOMPLETE"
    else:
        raise AssertionError("Expected incomplete future window to be rejected")
