import importlib
import json

def test_workspace_agent_history_persists_candidate_and_review(tmp_path, monkeypatch):
    db = tmp_path / "history.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    payload = {
        "generated_at_ms": 1766000000000,
        "cards": [{
            "symbol": "EURUSD", "card_type": "SCALP",
            "facts": {"candidate": {
                "candidate_id": "candidate-1", "direction": "BUY", "horizon": "SCALP",
                "entry": 1.1, "stop_loss": 1.099, "take_profits": [1.101, 1.102, 1.103],
                "score": 72
            }}
        }],
        "signal_reviews": [{
            "signal_id": "candidate-1", "status": "TP2_REACHED",
            "highest_target_reached": 2, "method": "CLOSED_OHLC_PROXY",
            "execution_result_confirmed": False
        }]
    }
    assert history.record_workspace_agent_signals(payload) == {"upserted": 1}
    result = history.get_workspace_agent_signal_history()
    assert result["count"] == 1
    item = result["items"][0]
    assert item["signal_id"] == "candidate-1"
    assert item["direction"] == "BUY"
    assert item["entry"] == 1.1
    assert item["review"]["status"] == "TP2_REACHED"
    assert item["execution_enabled"] is False

def test_workspace_agent_history_deduplicates_and_filters_symbol(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    payload = {"generated_at_ms": 1766000000000, "active_signals": [{
        "signal_id": "s1", "symbol": "GBPUSD", "direction": "SELL",
        "entry": 1.25, "stop_loss": 1.26, "take_profits": [1.24],
    }]}
    history.record_workspace_agent_signals(payload)
    history.record_workspace_agent_signals(payload)
    assert history.get_workspace_agent_signal_history(symbol="EURUSD")["count"] == 0
    assert history.get_workspace_agent_signal_history(symbol="GBPUSD")["count"] == 1

def test_workspace_agent_history_rejects_unsupported_symbol(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    history.record_workspace_agent_signals({"generated_at_ms": 1766000000000,
        "active_signals": [{"signal_id": "x", "symbol": "XAUUSD", "direction": "BUY"}]})
    assert history.get_workspace_agent_signal_history()["count"] == 0


def test_historical_review_updates_existing_card_after_candidate_disappears(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    generated = 1766000000000
    history.record_workspace_agent_signals({
        "generated_at_ms": generated,
        "cards": [{"symbol":"EURUSD","card_type":"SCALP","facts":{"candidate":{
            "candidate_id":"demo:history-1","direction":"BUY","horizon":"SCALP",
            "entry":1.1,"stop_loss":1.099,"take_profits":[1.101,1.102,1.103]
        }}}],
        "signal_reviews":[{"signal_id":"demo:history-1","symbol":"EURUSD","direction":"BUY",
            "horizon":"SCALP","entry":1.1,"stop_loss":1.099,"take_profits":[1.101,1.102,1.103],
            "signal_created_ms":generated,"status":"OPEN","method":"CLOSED_OHLC_PROXY"}]
    })
    history.record_workspace_agent_signals({
        "generated_at_ms": generated + 60000,
        "signal_reviews":[{"signal_id":"demo:history-1","symbol":"EURUSD","direction":"BUY",
            "horizon":"SCALP","entry":1.1,"stop_loss":1.099,"take_profits":[1.101,1.102,1.103],
            "signal_created_ms":generated,"status":"TP1_REACHED","method":"CLOSED_OHLC_PROXY"}]
    })
    item = history.get_workspace_agent_signal_history()["items"][0]
    assert item["generated_at_ms"] == generated
    assert item["card_type"] == "SCALP"
    assert item["review"]["status"] == "TP1_REACHED"
