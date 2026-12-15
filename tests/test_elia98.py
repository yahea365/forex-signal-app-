from __future__ import annotations

from app.quant_lab import elia98


def _snapshot():
    rows = [{"ts": 1_800_000_000_000 + i * 300_000,
             "open": 1.1, "high": 1.101, "low": 1.099, "close": 1.1005}
            for i in range(25)]
    return {
        "bars": {
            symbol: {"M5": rows, "M15": rows, "H1": rows}
            for symbol in ("EURUSD", "GBPUSD", "USDJPY")
        },
        "quotes": {},
        "now_ms": 1_800_000_000_000 + 30 * 300_000,
    }


def _runner(snapshot):
    assert set(snapshot["bars"]) == {"EURUSD", "GBPUSD"}
    cores = [
        {"id": core_id, "status": "READY", "horizons": {
            "30m": {"state": "PREDICTION"},
            "4h": {"state": "PREDICTION"},
            "24h": {"state": "PREDICTION"},
        }}
        for core_id in elia98.CORE_IDS
    ]
    return {"symbols": {
        symbol: {"eight_core": {"cores": cores},
                 "research_forecasts": {}}
        for symbol in ("EURUSD", "GBPUSD")
    }}


def test_elia98_builds_48_shadow_slots_and_keeps_scope_isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(elia98, "_LEDGER_PATH", tmp_path / "elia98.json")
    result = elia98.run_shadow_research(_snapshot(), _runner)
    assert result["state"] == "READY"
    assert result["engine_count"] == 8
    assert result["slot_count"] == 48
    assert len(result["slots"]) == 48
    assert {row["symbol"] for row in result["slots"]} == {"EURUSD", "GBPUSD"}
    assert {row["horizon"] for row in result["slots"]} == {"SCALP", "SWING", "MULTI_DAY"}
    assert all(row["execution_enabled"] is False for row in result["slots"])
    assert all(row["signal_published_to_elia_quant"] is False for row in result["slots"])
    assert result["ledger_rows"] == 48
    assert len(elia98.get_ledger(100)["items"]) == 48


def test_elia98_rejects_insufficient_market_data():
    snapshot = _snapshot()
    snapshot["bars"]["EURUSD"]["M5"] = []
    snapshot["bars"]["EURUSD"]["M15"] = []
    snapshot["bars"]["EURUSD"]["H1"] = []
    try:
        elia98.run_shadow_research(snapshot, _runner)
    except ValueError as exc:
        assert "INSUFFICIENT_VALIDATED_BARS:EURUSD" in str(exc)
    else:
        raise AssertionError("insufficient market data must not produce research slots")
