import time

from app.workspace_agent_store import get_workspace_agent_history, save_workspace_agent_snapshot


def test_all_workspace_cards_are_persisted_and_observation_cards_are_not_fabricated_as_trades(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "workspace.sqlite3"))
    now = int(time.time() * 1000)
    cards = [
        {"symbol": "EURUSD", "card_type": "SCALP", "facts": {"timeframe": "M5", "candidate": {
            "candidate_id": "workspace:eur:scalp", "direction": "BUY", "entry": 1.0729,
            "stop_loss": 1.0727, "take_profits": [1.0731, 1.0733, 1.0735],
            "signal_created_ms": now - 240_000, "tier": "VALID", "score": 65
        }}},
        {"symbol": "EURUSD", "card_type": "SWING", "facts": {"timeframe": "M15", "candidate": {
            "candidate_id": "workspace:eur:swing", "direction": "BUY", "entry": 1.0729,
            "stop_loss": 1.0725, "take_profits": [1.0733, 1.0736, 1.0739],
            "signal_created_ms": now - 240_000
        }}},
        {"symbol": "EURUSD", "card_type": "MULTI_DAY", "facts": {"timeframe": "H4", "candidate": {
            "candidate_id": "workspace:eur:multi", "direction": "SELL", "entry": 1.0679,
            "stop_loss": 1.0700, "take_profits": [1.0657, 1.0635, 1.0613],
            "signal_created_ms": now - 240_000
        }}},
        {"symbol": "EURUSD", "card_type": "FUTURE_TURNING_POINT", "facts": {
            "timeframe": "H1", "last_close": 1.0701, "trend": "UNKNOWN",
            "recent_support_zone_low": 1.0662, "recent_resistance_zone_high": 1.0746
        }},
    ]
    first = {"run_id": 1, "generated_at_ms": now - 240_000, "cards": cards}
    assert save_workspace_agent_snapshot(first)["stored"] == 4

    second = {"run_id": 2, "generated_at_ms": now, "cards": cards,
              "signal_reviews": [{"signal_id": "workspace:eur:scalp", "status": "TP2_REACHED",
                                  "highest_target_reached": 2, "method": "CLOSED_OHLC_PROXY",
                                  "execution_result_confirmed": False}]}
    save_workspace_agent_snapshot(second)

    result = get_workspace_agent_history(limit=200)
    rows = result["signals"]
    assert len(rows) == 4
    by_id = {row["signal_id"]: row for row in rows}
    assert by_id["workspace:eur:scalp"]["data"]["review"]["status"] == "TP2_REACHED"
    observation = next(row for row in rows if row["horizon"] == "REVERSAL")
    assert observation["direction"] == "UNKNOWN"
    assert observation["data"]["review"]["status"] == "OBSERVATION_ONLY"
    assert observation["data"].get("entry") is None
    assert all(row["data"]["execution_enabled"] is False for row in rows)
