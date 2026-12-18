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
                "candidate_id": "demo:candidate-1", "direction": "BUY", "horizon": "SCALP",
                "entry": 1.1, "stop_loss": 1.099, "take_profits": [1.101, 1.102, 1.103],
                "score": 72
            }}
        }],
        "signal_reviews": [{
            "signal_id": "demo:candidate-1", "status": "TP2_REACHED",
            "highest_target_reached": 2, "method": "CLOSED_OHLC_PROXY",
            "execution_result_confirmed": False
        }]
    }
    assert history.record_workspace_agent_signals(payload)["upserted"] == 1
    result = history.get_workspace_agent_signal_history()
    assert result["count"] == 1
    item = result["items"][0]
    assert item["signal_id"] == "demo:candidate-1"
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
    old = int(time.time() * 1000) - 240_000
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
    now = int(time.time() * 1000) - 240_000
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
    old = int(time.time() * 1000) - 240_000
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

def test_workspace_history_backfills_retained_legacy_snapshots(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "history.sqlite3"))
    import app.workspace_agent_signal_history as history
    importlib.reload(history)
    db = history._connect()
    old = int(time.time() * 1000) - 240_000
    payload = {"generated_at_ms": old, "cards": [{
        "symbol": "EURUSD", "card_type": "SCALP", "evidence_state": "RESEARCH_ONLY",
        "decision": "OBSERVE_ONLY", "facts": {"candidate": {
            "candidate_id": "demo:legacy-snapshot-1", "direction": "BUY",
            "horizon": "SCALP", "entry": 1.1, "stop_loss": 1.099,
            "take_profits": [1.101, 1.102, 1.103], "source_candle_ts": old
        }}
    }], "signal_reviews": [{"signal_id": "demo:legacy-snapshot-1", "status": "TP1_REACHED",
        "highest_target_reached": 1, "target_events": [{"target": 1, "bar_ts": old + 60000}]}]}
    db.execute("""CREATE TABLE workspace_agent_snapshots(
        id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER NOT NULL,
        generated_at_ms INTEGER NOT NULL, received_at_ms INTEGER NOT NULL,
        status TEXT NOT NULL, cards_json TEXT NOT NULL, payload_json TEXT NOT NULL
    )""")
    db.execute("INSERT INTO workspace_agent_snapshots(run_id,generated_at_ms,received_at_ms,status,cards_json,payload_json) VALUES(1,?,?,?,?,?)",
        (old, old, "COMPLETED", json.dumps(payload["cards"]), json.dumps(payload)))
    db.commit()
    db.close()
    result = history.get_workspace_agent_signal_history()
    assert result["count"] == 1
    item = result["items"][0]
    assert item["signal_id"] == "demo:legacy-snapshot-1"
    assert item["source"] == "WORKSPACE_AGENT"
    assert item["generated_at_ms"] == old
    assert item["performance_eligible"] is False
    assert item["review"]["status"] == "TP1_REACHED"
    assert item["review"]["target_events"][0]["target"] == 1
    assert history.get_workspace_agent_signal_history()["count"] == 1


def test_workspace_snapshot_persists_only_workspace_native_reviews(tmp_path, monkeypatch):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "snapshot.sqlite3"))
    from app.workspace_agent_store import save_workspace_agent_snapshot
    result = save_workspace_agent_snapshot({
        "run_id": 11, "generated_at_ms": 1766000000000, "status": "COMPLETED",
        "cards": [{"symbol": "EURUSD", "card_type": "SCALP", "facts": {
            "candidate": {"candidate_id": "demo:snapshot-review", "direction": "BUY"}}}],
        "signal_reviews": [
            {"signal_id": "demo:snapshot-review", "status": "TP1_REACHED"},
            {"signal_id": "core:must-not-leak", "status": "STOP_LOSS"},
        ],
    })
    assert result["stored"] == 1
    db = sqlite3.connect(tmp_path / "snapshot.sqlite3")
    payload = json.loads(db.execute("SELECT payload_json FROM workspace_agent_snapshots WHERE run_id=11").fetchone()[0])
    db.close()
    assert [x["signal_id"] for x in payload["signal_reviews"]] == ["demo:snapshot-review"]
