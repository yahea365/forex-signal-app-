from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.quant_lab.yas import router as yas_router


def _bars(count: int, step: int = 300_000):
    return [
        {
            "ts": 1_800_000_000_000 + i * step,
            "open": 1.1000 + i * 0.0001,
            "high": 1.1003 + i * 0.0001,
            "low": 1.0998 + i * 0.0001,
            "close": 1.1002 + i * 0.0001,
        }
        for i in range(count)
    ]


def test_chart_api_returns_only_closed_validated_bars(monkeypatch):
    rows = _bars(80)
    received_at = rows[-1]["ts"] + 300_000
    monkeypatch.setattr(
        yas_router,
        "_shared_quant_snapshot",
        lambda: (
            {
                "provider": "ELIA_QUANT_SHARED_READ_ONLY",
                "received_at_ms": received_at,
                "snapshot_id": "test-snapshot",
            },
            {},
        ),
    )
    monkeypatch.setattr(yas_router, "_validated_bars", lambda *_args: rows)

    result = yas_router.yas_chart_bars("EURUSD", "M5", 70)

    assert result["read_only"] is True
    assert result["closed_bars_only"] is True
    assert result["execution_enabled"] is False
    assert result["snapshot_id"] == "test-snapshot"
    assert result["count"] == 70
    assert result["bars"] == rows[-70:]
    assert all(row["ts"] + 300_000 <= received_at for row in result["bars"])


def test_chart_api_rejects_unsupported_symbol_and_timeframe():
    with pytest.raises(HTTPException) as symbol_error:
        yas_router.yas_chart_bars("USDJPY", "M5", 100)
    assert symbol_error.value.status_code == 422

    with pytest.raises(HTTPException) as timeframe_error:
        yas_router.yas_chart_bars("EURUSD", "M30", 100)
    assert timeframe_error.value.status_code == 422


def test_chart_api_rejects_missing_shared_snapshot(monkeypatch):
    monkeypatch.setattr(yas_router, "_shared_quant_snapshot", lambda: (None, {}))
    with pytest.raises(HTTPException) as error:
        yas_router.yas_chart_bars("EURUSD", "M5", 100)
    assert error.value.status_code == 503
