from __future__ import annotations

from app.quant_lab.forward_ledger import record_forecast, resolve_forecast


def test_forward_ledger_accepts_usdjpy_and_uses_jpy_pip_cost(tmp_path):
    db = str(tmp_path / "ledger.sqlite3")
    created = record_forecast({
        "symbol": "USDJPY", "cycle": "SWING", "horizon": "4h",
        "reference_price": 150.0,
        "probabilities": {"DOWN": 0.1, "FLAT": 0.1, "UP": 0.8},
        "spread_pips": 0.5, "slippage_pips": 0.5,
    }, path=db)
    assert created["state"] == "RECORDED"
    resolved = resolve_forecast(created["id"], 0.0001, path=db)
    assert resolved["state"] == "RESOLVED"
    assert resolved["estimated_cost_return"] > 0
    assert resolved["net_outcome_return"] < resolved["gross_outcome_return"]
