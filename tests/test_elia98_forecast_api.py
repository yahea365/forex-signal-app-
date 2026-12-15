import math

from fastapi import HTTPException

from app.quant_lab.elia98 import router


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
