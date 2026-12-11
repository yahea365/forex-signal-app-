from __future__ import annotations

from app.quant_lab.forward_ledger import record_forecast, resolve_due_forecasts, ledger_metrics


def test_forecast_record_is_idempotent_for_same_snapshot(tmp_path):
    db = str(tmp_path / "ledger.sqlite3")
    payload = {
        "symbol": "EURUSD", "cycle": "SCALP", "horizon": "30m",
        "reference_price": 1.1, "probabilities": {"DOWN": 0.1, "FLAT": 0.2, "UP": 0.7},
        "spread_pips": 0.4, "created_ms": 1_000_000,
    }
    first = record_forecast(payload, path=db)
    second = record_forecast(payload, path=db)
    assert first["state"] == "RECORDED"
    assert second["state"] == "ALREADY_RECORDED"
    assert first["id"] == second["id"]


def test_matured_forecast_resolves_from_first_closed_m15_after_horizon(tmp_path):
    db = str(tmp_path / "ledger.sqlite3")
    created_ms = 1_000_000
    item = record_forecast({
        "symbol": "USDJPY", "cycle": "SCALP", "horizon": "30m",
        "reference_price": 150.0,
        "probabilities": {"DOWN": 0.1, "FLAT": 0.1, "UP": 0.8},
        "spread_pips": 0.2, "created_ms": created_ms,
    }, path=db)
    assert item["state"] == "RECORDED"
    target_close_ms = created_ms + 30 * 60_000
    snapshot = {
        "now_ms": target_close_ms + 60_000,
        "bars": {"USDJPY": {"M15": [
            {"ts": target_close_ms - 15 * 60_000, "close": 150.15, "complete": True}
        ]}}
    }
    result = resolve_due_forecasts(snapshot, path=db)
    assert result["resolved"] == 1
    assert result["items"][0]["horizon"] == "30m"
    assert result["items"][0]["outcome_class"] == "UP"
    assert ledger_metrics(path=db)["resolved"] == 1
