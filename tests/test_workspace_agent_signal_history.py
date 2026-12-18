import importlib
import json
import sqlite3
import time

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
    assert history.record_workspace_agent_signals(payload)["upserted"] == 1
    result = history.get_workspace_agent_signal_history()
    assert result["count"] == 1
    item = result["items"][0]
    assert item["signal_id"] == "candidate-1"
    assert item["direction"] == "BUY"
    assert item["entry"] == 1.1
    assert item["review"]["status"] == "TP2_REACHED"
    assert item["execution_enabled"] is False

def test_workspace_agent_history_deduplicates_and_excludes_core_bridge_signals(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    payload = {"generated_at_ms": 1766000000000, "active_signals": [{
        "signal_id": "v4:core-1", "symbol": "GBPUSD", "direction": "SELL",
        "entry": 1.25, "stop_loss": 1.26, "take_profits": [1.24],
    }], "cards": [{"symbol":"EURUSD","card_type":"SCALP","facts":{"candidate":{
        "candidate_id":"demo:workspace-1","direction":"BUY","horizon":"SCALP",
        "entry":1.1,"stop_loss":1.099,"take_profits":[1.101]}}}]}
    first = history.record_workspace_agent_signals(payload)
    second = history.record_workspace_agent_signals(payload)
    assert first["upserted"] == 1
    assert second["upserted"] == 1
    assert first["excluded_core_signals"] == 1
    assert history.get_workspace_agent_signal_history(symbol="GBPUSD")["count"] == 0
    assert history.get_workspace_agent_signal_history(symbol="EURUSD")["count"] == 1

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


def test_workspace_history_archives_after_three_minutes_with_provenance(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    monkeypatch.setenv("ELIA_WORKSPACE_PROJECT_ID", "workspace-test")
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    old = int(time.time() * 1000) - 360_000
    history.record_workspace_agent_signals({"generated_at_ms": old, "cards": [{
        "symbol":"EURUSD","card_type":"SWING","facts":{"candidate":{
            "candidate_id":"demo:archive-1","direction":"BUY","horizon":"SWING",
            "entry":1.1,"stop_loss":1.099,"take_profits":[1.101,1.102,1.103]}}
    }]})
    result = history.get_workspace_agent_signal_history()
    assert result["count"] == 1
    item = result["items"][0]
    assert item["workspace_project_id"] == "workspace-test"
    assert item["source"] == "WORKSPACE_AGENT"
    assert item["archived_at_ms"] == old + history.ARCHIVE_AFTER_MS
    assert item["execution_enabled"] is False


def test_workspace_performance_excludes_research_and_counts_only_approved_workspace_outputs(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    now = int(time.time() * 1000) - 360_000
    payload = {"generated_at_ms": now, "cards": [
        {"symbol":"EURUSD","card_type":"SCALP","evidence_state":"RESEARCH_ONLY","decision":"OBSERVE_ONLY",
         "facts":{"candidate":{"candidate_id":"demo:research","direction":"BUY","horizon":"SCALP",
         "entry":1.1,"stop_loss":1.099,"take_profits":[1.101]}}},
        {"symbol":"GBPUSD","card_type":"SWING","evidence_state":"VALIDATED","decision":"READY_FOR_TEAM_REVIEW",
         "facts":{"candidate":{"candidate_id":"demo:approved","direction":"SELL","horizon":"SWING",
         "entry":1.27,"stop_loss":1.275,"take_profits":[1.265],"performance_eligible":True,
         "validation_state":"APPROVED","engine_id":"TECH_SWING"}}}
    ], "signal_reviews":[{"signal_id":"demo:approved","status":"TP1_REACHED",
        "highest_target_reached":1,"terminal":True,"target_events":[{"target":1,"bar_ts":now+60_000}],
        "execution_enabled":False}]}
    history.record_workspace_agent_signals(payload)
    performance = history.get_workspace_agent_signal_performance()
    assert performance["total"] == 1
    assert performance["tp1"] == 1
    assert performance["wins"] == 1
    assert performance["research_excluded"] == 1
    assert performance["by_horizon"]["SWING"]["total"] == 1
    assert performance["by_engine"]["TECH_SWING"]["wins"] == 1


def test_legacy_history_recovers_only_records_with_workspace_card_provenance(tmp_path, monkeypatch):
    path = tmp_path / "legacy.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(path))
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE workspace_agent_signal_history(
        signal_id TEXT PRIMARY KEY,symbol TEXT NOT NULL,direction TEXT NOT NULL,
        generated_at_ms INTEGER NOT NULL,payload_json TEXT NOT NULL,review_json TEXT NOT NULL,
        updated_at_ms INTEGER NOT NULL)""")
    stamp = int(time.time() * 1000) - 600_000
    workspace_payload = {"card_type":"SCALP","evidence_state":"RESEARCH_ONLY",
        "candidate_id":"demo:legacy-1","entry":1.1,"stop_loss":1.099,
        "take_profits":[1.101],"horizon":"SCALP"}
    core_payload = {"engine":"ELIA QUANT V4","entry":1.1,"stop_loss":1.099}
    db.execute("INSERT INTO workspace_agent_signal_history VALUES(?,?,?,?,?,?,?)",
        ("demo:legacy-1","EURUSD","BUY",stamp,json.dumps(workspace_payload),"{}",stamp))
    db.execute("INSERT INTO workspace_agent_signal_history VALUES(?,?,?,?,?,?,?)",
        ("v4:legacy-core","GBPUSD","SELL",stamp,json.dumps(core_payload),"{}",stamp))
    db.commit()
    db.close()
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    result = history.get_workspace_agent_signal_history()
    assert [x["signal_id"] for x in result["items"]] == ["demo:legacy-1"]
    assert result["items"][0]["source"] == "WORKSPACE_AGENT"
    assert result["items"][0]["performance_eligible"] is False


def test_workspace_history_never_overwrites_core_row_on_id_collision(tmp_path, monkeypatch):
    path = tmp_path / "history.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(path))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    history._connect().close()
    db = sqlite3.connect(path)
    db.execute("""INSERT INTO workspace_agent_signal_history
        (signal_id,symbol,direction,generated_at_ms,payload_json,review_json,updated_at_ms,
         workspace_project_id,source,performance_eligible,engine_id)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        ("demo:collision","GBPUSD","SELL",1766000000000,
         json.dumps({"engine":"ELIA_QUANT_CORE"}),"{}",1766000000000,
         "ELIA_QUANT","ELIA_QUANT_BRIDGE",0,"CORE"))
    db.commit()
    db.close()
    result = history.record_workspace_agent_signals({"cards":[{
        "symbol":"EURUSD","card_type":"SCALP","facts":{"candidate":{
            "candidate_id":"demo:collision","direction":"BUY","horizon":"SCALP",
            "entry":1.1,"stop_loss":1.099,"take_profits":[1.101]}}
    }]})
    assert result["upserted"] == 0
    db = sqlite3.connect(path)
    row = db.execute("SELECT symbol,source,workspace_project_id FROM workspace_agent_signal_history WHERE signal_id='demo:collision'").fetchone()
    db.close()
    assert row == ("GBPUSD","ELIA_QUANT_BRIDGE","ELIA_QUANT")


def test_workspace_history_does_not_count_partial_tp_as_full_win(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    old = int(time.time() * 1000) - 360_000
    history.record_workspace_agent_signals({"generated_at_ms":old,"cards":[{
        "symbol":"EURUSD","card_type":"SCALP","evidence_state":"VALIDATED",
        "decision":"READY_FOR_TEAM_REVIEW","facts":{"candidate":{
            "candidate_id":"demo:partial","direction":"BUY","horizon":"SCALP",
            "entry":1.1,"stop_loss":1.099,"take_profits":[1.101,1.102,1.103],
            "performance_eligible":True,"validation_state":"VALIDATED"}}
    }],"signal_reviews":[{"signal_id":"demo:partial","status":"STOP_AFTER_TP1",
        "highest_target_reached":1,"terminal":True,"stop_event":{"bar_ts":old+60_000}}]})
    p=history.get_workspace_agent_signal_performance()
    assert p["total"] == 1
    assert p["tp1"] == 1
    assert p["wins"] == 0
    assert p["losses"] == 0
    assert p["pending"] == 0
    assert p["partial_stop"] == 1
    assert p["sl"] == 1

def test_workspace_card_is_not_archived_before_five_minutes(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    issued = int(time.time() * 1000) - 299_000
    history.record_workspace_agent_signals({"generated_at_ms": issued, "cards": [{
        "symbol": "EURUSD", "card_type": "SCALP", "facts": {"candidate": {
            "candidate_id": "demo:five-minute-boundary", "direction": "BUY", "horizon": "SCALP",
            "entry": 1.1, "stop_loss": 1.099, "take_profits": [1.101]}}
    }]})
    assert history.get_workspace_agent_signal_history()["count"] == 0
    db = history._connect()
    row = db.execute("SELECT archived_at_ms FROM workspace_agent_signal_history WHERE signal_id=?",
                     ("demo:five-minute-boundary",)).fetchone()
    db.close()
    assert row["archived_at_ms"] is None


def test_workspace_card_archives_at_five_minutes_and_not_core_signals(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    issued = int(time.time() * 1000) - 301_000
    history.record_workspace_agent_signals({"generated_at_ms": issued, "active_signals": [{
        "signal_id": "v4:never-workspace-history", "symbol": "EURUSD", "direction": "BUY"
    }], "cards": [{
        "symbol": "GBPUSD", "card_type": "SWING", "facts": {"candidate": {
            "candidate_id": "demo:five-minute-archive", "direction": "SELL", "horizon": "SWING",
            "entry": 1.27, "stop_loss": 1.275, "take_profits": [1.265]}}
    }]})
    result = history.get_workspace_agent_signal_history()
    assert result["count"] == 1
    assert result["items"][0]["signal_id"] == "demo:five-minute-archive"
    assert result["items"][0]["source"] == "WORKSPACE_AGENT"
    assert result["items"][0]["archived_at_ms"] == issued + 300_000



def test_workspace_candidate_alerts_are_saved_but_other_alerts_and_core_feed_are_excluded(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    issued = int(time.time() * 1000) - 360_000
    history.record_workspace_agent_signals({
        "generated_at_ms": issued,
        "active_signals": [{"signal_id": "core-feed-id", "symbol": "EURUSD", "direction": "BUY"}],
        "protection_alerts": [
            {"alert_type": "DEMO_SIGNAL_CANDIDATE", "signal_id": "workspace-alert-id",
             "symbol": "EURUSD", "direction": "BUY", "horizon": "SCALP",
             "signal_created_ms": issued, "entry": 1.1, "stop_loss": 1.099,
             "take_profits": [1.101, 1.102]},
            {"alert_type": "REVERSAL_RISK_WARNING", "signal_id": "event-only-id",
             "symbol": "GBPUSD", "direction": "SELL", "horizon": "SWING"}
        ]
    })
    result = history.get_workspace_agent_signal_history()
    assert [item["signal_id"] for item in result["items"]] == ["workspace-alert-id"]
    assert result["items"][0]["source"] == "WORKSPACE_AGENT"
    assert result["items"][0]["execution_enabled"] is False


def test_live_bid_quote_records_buy_targets_and_preserves_them_when_stop_later_hits(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "live.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    now = int(time.time() * 1000)
    issued = now - 360_000
    history.record_workspace_agent_signals({"generated_at_ms": issued, "cards": [{
        "symbol": "EURUSD", "card_type": "SCALP", "facts": {"candidate": {
            "candidate_id": "live-buy-1", "direction": "BUY", "horizon": "SCALP",
            "entry": 1.1000, "stop_loss": 1.0990,
            "take_profits": [1.1010, 1.1020, 1.1030]}}
    }]})
    first = history.review_workspace_signals_live({
        "EURUSD": {"bid": 1.1021, "ask": 1.1022, "timestamp_ms": now}
    }, now_ms=now)
    assert first["reviewed"] == 1
    item = history.get_workspace_agent_signal_history()["items"][0]
    assert item["review"]["method"] == "LIVE_BID_ASK_QUOTE"
    assert item["review"]["quote_side"] == "BID"
    assert item["review"]["highest_target_reached"] == 2
    assert item["review"]["targets_touched"] == [1, 2]
    assert item["review"]["stop_loss_touched"] is False
    assert item["review"]["status"] == "TP2_REACHED"
    assert item["review"]["execution_result_confirmed"] is False

    # A later closed-OHLC worker update must not overwrite live TP1/TP2 evidence.
    history.record_workspace_agent_signals({"signal_reviews": [{
        "signal_id": "live-buy-1", "status": "WAITING_FOR_CLOSED_BAR",
        "highest_target_reached": 0, "stop_loss_touched": False,
        "method": "CLOSED_OHLC_PROXY"
    }]})
    preserved = history.get_workspace_agent_signal_history()["items"][0]["review"]
    assert preserved["method"] == "LIVE_BID_ASK_QUOTE"
    assert preserved["highest_target_reached"] == 2
    assert preserved["targets_touched"] == [1, 2]

    later = now + 1000
    history.review_workspace_signals_live({
        "EURUSD": {"bid": 1.0988, "ask": 1.0989, "timestamp_ms": later}
    }, now_ms=later)
    item = history.get_workspace_agent_signal_history()["items"][0]
    assert item["review"]["status"] == "STOP_AFTER_TP2"
    assert item["review"]["highest_target_reached"] == 2
    assert item["review"]["stop_loss_touched"] is True
    assert item["review"]["terminal"] is True


def test_live_sell_review_uses_ask_and_ignores_stale_quotes(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "live-sell.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    now = int(time.time() * 1000)
    issued = now - 360_000
    history.record_workspace_agent_signals({"generated_at_ms": issued, "cards": [{
        "symbol": "GBPUSD", "card_type": "SCALP", "facts": {"candidate": {
            "candidate_id": "live-sell-1", "direction": "SELL", "horizon": "SCALP",
            "entry": 1.2800, "stop_loss": 1.2810,
            "take_profits": [1.2790, 1.2780, 1.2770]}}
    }]})
    stale = history.review_workspace_signals_live({
        "GBPUSD": {"bid": 1.2788, "ask": 1.2789, "timestamp_ms": now - 120_000}
    }, now_ms=now, max_age_ms=30_000)
    assert stale["reviewed"] == 0
    assert history.get_workspace_agent_signal_history()["items"][0]["review"] == {}

    fresh = history.review_workspace_signals_live({
        "GBPUSD": {"bid": 1.2788, "ask": 1.2789, "timestamp_ms": now}
    }, now_ms=now, max_age_ms=30_000)
    assert fresh["reviewed"] == 1
    review = history.get_workspace_agent_signal_history()["items"][0]["review"]
    assert review["quote_side"] == "ASK"
    assert review["highest_target_reached"] == 1
    assert review["targets_touched"] == [1]
    assert review["status"] == "TP1_REACHED"


def test_live_review_continues_after_tp2_and_preserves_prior_target_on_expiry(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "live-terminal.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    now = int(time.time() * 1000)
    issued = now - 360_000
    history.record_workspace_agent_signals({
        "generated_at_ms": issued,
        "cards": [{"symbol": "EURUSD", "card_type": "SWING", "facts": {"candidate": {
            "candidate_id": "live-tp2-terminal-flag", "direction": "BUY", "horizon": "SWING",
            "entry": 1.1000, "stop_loss": 1.0990,
            "take_profits": [1.1010, 1.1020, 1.1030], "expires_minutes": 60
        }}}],
        "signal_reviews": [{"signal_id": "live-tp2-terminal-flag", "status": "TP2_REACHED",
            "highest_target_reached": 2, "targets_touched": [1, 2],
            "stop_loss_touched": False, "terminal": True,
            "method": "LIVE_BID_ASK_QUOTE"}]
    })
    history.review_workspace_signals_live({
        "EURUSD": {"bid": 1.1031, "ask": 1.1032, "timestamp_ms": now}
    }, now_ms=now)
    review = history.get_workspace_agent_signal_history()["items"][0]["review"]
    assert review["status"] == "TP3_REACHED"
    assert review["highest_target_reached"] == 3
    assert review["terminal"] is True

    # A separate signal whose expiry passed keeps TP1 but is not credited with
    # targets touched by prices observed after its validity window.
    expired_issue = now - 360_000
    history.record_workspace_agent_signals({
        "generated_at_ms": expired_issue,
        "cards": [{"symbol": "GBPUSD", "card_type": "SCALP", "facts": {"candidate": {
            "candidate_id": "live-expired-after-tp1", "direction": "BUY", "horizon": "SCALP",
            "entry": 1.2800, "stop_loss": 1.2790,
            "take_profits": [1.2810, 1.2820, 1.2830], "expires_minutes": 5
        }}}],
        "signal_reviews": [{"signal_id": "live-expired-after-tp1", "status": "TP1_REACHED",
            "highest_target_reached": 1, "targets_touched": [1],
            "stop_loss_touched": False, "terminal": True,
            "method": "LIVE_BID_ASK_QUOTE"}]
    })
    history.review_workspace_signals_live({
        "GBPUSD": {"bid": 1.2840, "ask": 1.2841, "timestamp_ms": now}
    }, now_ms=now)
    items = {x["signal_id"]: x for x in history.get_workspace_agent_signal_history()["items"]}
    expired = items["live-expired-after-tp1"]["review"]
    assert expired["status"] == "EXPIRED"
    assert expired["highest_target_reached"] == 1
    assert expired["targets_touched"] == [1]


def test_live_review_does_not_inherit_or_accept_ohlc_proxy_target_hits(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "proxy-separation.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    now = int(time.time() * 1000)
    issued = now - 360_000
    history.record_workspace_agent_signals({
        "generated_at_ms": issued,
        "cards": [{"symbol": "EURUSD", "card_type": "SCALP", "facts": {"candidate": {
            "candidate_id": "proxy-separation-1", "direction": "BUY", "horizon": "SCALP",
            "entry": 1.1000, "stop_loss": 1.0990,
            "take_profits": [1.1010, 1.1020, 1.1030], "expires_minutes": 60
        }}}],
        "signal_reviews": [{"signal_id": "proxy-separation-1", "status": "TP2_REACHED",
            "highest_target_reached": 2, "targets_touched": [1, 2],
            "method": "CLOSED_OHLC_PROXY", "terminal": False}]
    })
    history.review_workspace_signals_live({
        "EURUSD": {"bid": 1.1005, "ask": 1.1006, "timestamp_ms": now}
    }, now_ms=now)
    review = history.get_workspace_agent_signal_history()["items"][0]["review"]
    assert review["method"] == "LIVE_BID_ASK_QUOTE"
    assert review["status"] == "OPEN"
    assert review["highest_target_reached"] == 0
    assert review["targets_touched"] == []
    assert review["ohlc_proxy_review"]["highest_target_reached"] == 2

    history.record_workspace_agent_signals({"signal_reviews": [{
        "signal_id": "proxy-separation-1", "status": "TP3_REACHED",
        "highest_target_reached": 3, "targets_touched": [1, 2, 3],
        "method": "CLOSED_OHLC_PROXY", "terminal": True
    }]})
    review = history.get_workspace_agent_signal_history()["items"][0]["review"]
    assert review["method"] == "LIVE_BID_ASK_QUOTE"
    assert review["highest_target_reached"] == 0
    assert review["targets_touched"] == []
