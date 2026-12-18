import time

from app.workspace_agent_signal_history import (
    get_workspace_agent_signal_history,
    record_workspace_agent_signals,
)


def test_all_workspace_cards_enter_isolated_history_and_observation_has_no_fake_levels(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "workspace-history.sqlite3"))
    now = int(time.time() * 1000) - 360_000
    cards = [
        {"symbol": "EURUSD", "card_type": "SCALP", "facts": {"candidate": {
            "candidate_id": "workspace:eur:scalp", "direction": "BUY", "entry": 1.0729,
            "stop_loss": 1.0727, "take_profits": [1.0731, 1.0733, 1.0735],
            "signal_created_ms": now, "tier": "VALID", "score": 65
        }}},
        {"symbol": "EURUSD", "card_type": "SWING", "facts": {"candidate": {
            "candidate_id": "workspace:eur:swing", "direction": "BUY", "entry": 1.0729,
            "stop_loss": 1.0725, "take_profits": [1.0733, 1.0736, 1.0739],
            "signal_created_ms": now
        }}},
        {"symbol": "EURUSD", "card_type": "MULTI_DAY", "facts": {"candidate": {
            "candidate_id": "workspace:eur:multi", "direction": "SELL", "entry": 1.0679,
            "stop_loss": 1.0700, "take_profits": [1.0657, 1.0635, 1.0613],
            "signal_created_ms": now
        }}},
        {"symbol": "EURUSD", "card_type": "FUTURE_TURNING_POINT", "facts": {
            "timeframe": "H1", "last_close": 1.0701, "trend": "UNKNOWN",
            "recent_support_zone_low": 1.0662, "recent_resistance_zone_high": 1.0746
        }},
    ]
    payload = {"generated_at_ms": now, "cards": cards, "signal_reviews": [
        {"signal_id": "workspace:eur:scalp", "status": "TP2_REACHED",
         "highest_target_reached": 2, "method": "CLOSED_OHLC_PROXY",
         "execution_result_confirmed": False}
    ]}
    assert record_workspace_agent_signals(payload)["upserted"] == 4
    result = get_workspace_agent_signal_history(limit=100)
    assert result["count"] == 4
    by_id = {row["signal_id"]: row for row in result["items"]}
    assert by_id["workspace:eur:scalp"]["review"]["status"] == "TP2_REACHED"
    observation = next(row for row in result["items"] if row["horizon"] == "REVERSAL")
    assert observation["direction"] == "UNKNOWN"
    assert observation["review"]["status"] == "OBSERVATION_ONLY"
    assert observation.get("entry") is None
    assert observation.get("take_profits") == []
    assert all(row["source"] == "WORKSPACE_AGENT" for row in result["items"])
    assert all(row["execution_enabled"] is False for row in result["items"])
