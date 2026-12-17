import json
from app import workspace_agent_signal_history as history

def test_persist_deduplicate_filter_and_review(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    payload={"generated_at_ms":1766000000000,"active_signals":[
        {"signal_id":"sig-1","symbol":"EURUSD","direction":"BUY","entry":1.1,"stop_loss":1.09,
         "take_profits":[1.11,1.12],"generated_at_ms":1766000000000,"review":{"status":"TP1_REACHED"}}]}
    assert history.record_workspace_agent_signals(payload)=={"upserted":1}
    assert history.record_workspace_agent_signals(payload)=={"upserted":1}
    result=history.get_workspace_agent_signal_history(10,"EURUSD")
    assert result["count"]==1
    item=result["items"][0]
    assert item["signal_id"]=="sig-1"
    assert item["review"]["status"]=="TP1_REACHED"
    assert item["execution_enabled"] is False
    assert history.get_workspace_agent_signal_history(10,"GBPUSD")["count"]==0

def test_cards_are_saved_as_research_only(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    payload={"cards":[{"symbol":"GBPUSD","card_type":"SWING","facts":{"candidate":{
      "candidate_id":"candidate-2","direction":"SELL","entry":1.27,"stop_loss":1.28,
      "take_profits":[1.26],"generated_at_ms":1766000000000}}}]}
    history.record_workspace_agent_signals(payload)
    item=history.get_workspace_agent_signal_history()["items"][0]
    assert item["evidence_state"]=="RESEARCH_ONLY"
    assert item["direction"]=="SELL"
    assert item["outcome_status"]=="PENDING_REVIEW"

def test_final_review_updates_signal_after_it_leaves_active_feed(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    first={"active_signals":[{"signal_id":"closed-1","symbol":"EURUSD","direction":"BUY",
      "entry":1.1,"stop_loss":1.09,"take_profits":[1.11],"generated_at_ms":1766000000000}]}
    history.record_workspace_agent_signals(first)
    review={"signal_id":"closed-1","status":"TP1_REACHED","highest_target_reached":1,
      "updated_at_ms":1766000060000,"method":"CLOSED_OHLC_PROXY"}
    history.record_workspace_agent_signals({"signal_reviews":[review]})
    item=history.get_workspace_agent_signal_history()["items"][0]
    assert item["review"]["status"]=="TP1_REACHED"
    assert item["review"]["highest_target_reached"]==1
