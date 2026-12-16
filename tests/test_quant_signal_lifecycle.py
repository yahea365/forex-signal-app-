import json
from app.quant_lab import auto_signal_history as history


def _analysis():
    return {"symbols": {"EURUSD": {"signals": [{
        "direction": "BUY", "entry": 1.1000, "stop_loss": 1.0900,
        "take_profits": [1.1010, 1.1020, 1.1030],
        "cycle": "SCALP", "engine": "CORE_1", "expires_minutes": 60,
    }]}}}


def test_quote_jump_across_all_targets_closes_signal(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    initial = {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}
    created = history.update_signal_history(_analysis(), initial, db)
    assert created["created_count"] == 1
    jumped = {"quotes": {"EURUSD": {"bid": 1.1040, "ask": 1.1042}}}
    result = history.update_signal_history({}, jumped, db)
    assert result["transition_count"] == 1
    assert result["transitions"][0]["status"] == "TP3_DONE"
    listed = history.list_signal_history(path=db)
    assert listed["open"] == 0
    assert listed["items"][0]["current_target"] == 3
    assert listed["items"][0]["status"] == "TP3_DONE"


def test_signal_does_not_expire_just_because_time_passes_or_quote_is_missing(tmp_path, monkeypatch):
    clock = {"now": 1_800_000_000}
    monkeypatch.setattr(history.time, "time", lambda: clock["now"])
    db = str(tmp_path / "signals.sqlite3")
    initial = {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}
    history.update_signal_history(_analysis(), initial, db)
    clock["now"] += 365 * 24 * 60 * 60
    result = history.update_signal_history({}, {"quotes": {}}, db)
    assert result["transition_count"] == 0
    assert history.list_signal_history(path=db)["open"] == 1


def test_signal_remains_open_after_ttl_when_valid_quote_has_not_hit_sl_or_tp(tmp_path, monkeypatch):
    clock = {"now": 1_800_000_000}
    monkeypatch.setattr(history.time, "time", lambda: clock["now"])
    db = str(tmp_path / "signals.sqlite3")
    initial = {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}
    history.update_signal_history(_analysis(), initial, db)
    clock["now"] += 61 * 60
    result = history.update_signal_history({}, {"quotes": {"EURUSD": {"bid": 1.1005, "ask": 1.1007}}}, db)
    assert result["transition_count"] == 0
    assert history.list_signal_history(path=db)["open"] == 1


def test_signal_resolves_by_market_target_after_nominal_ttl(tmp_path, monkeypatch):
    clock = {"now": 1_800_000_000}
    monkeypatch.setattr(history.time, "time", lambda: clock["now"])
    db = str(tmp_path / "signals.sqlite3")
    initial = {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}
    history.update_signal_history(_analysis(), initial, db)
    clock["now"] += 61 * 60
    result = history.update_signal_history({}, {"quotes": {"EURUSD": {"bid": 1.1015, "ask": 1.1017}}}, db)
    assert result["transition_count"] == 1
    assert result["transitions"][0]["status"] == "TP1"


def test_missing_quote_does_not_falsely_resolve_signal(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    initial = {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}
    history.update_signal_history(_analysis(), initial, db)
    result = history.update_signal_history({}, {"quotes": {}}, db)
    assert result["transition_count"] == 0
    assert history.list_signal_history(path=db)["open"] == 1


def test_sell_targets_use_ask_exit_price(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    analysis = {"symbols": {"EURUSD": {"signals": [{
        "direction": "SELL", "entry": 1.1000, "stop_loss": 1.1100,
        "take_profits": [1.0990, 1.0980], "cycle": "SCALP",
        "engine": "CORE_1", "expires_minutes": 60,
    }]}}}
    history.update_signal_history(analysis, {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}, db)
    result = history.update_signal_history({}, {"quotes": {"EURUSD": {"bid": 1.0970, "ask": 1.0972}}}, db)
    assert result["transitions"][0]["status"] == "TP2_DONE"
    assert history.list_signal_history(path=db)["open"] == 0


def test_tp_touch_takes_precedence_over_exit_committee_action(tmp_path, monkeypatch):
    from app.quant_lab import exit_committee as committee

    monkeypatch.setattr(
        committee, "evaluate_exit_committee",
        lambda *args, **kwargs: {
            "version": "test", "state": "EXIT", "action": "EXIT_NOW",
            "action_label_fa": "test exit", "components": {},
            "execution_enabled": False, "broker_order_sent": False,
        },
    )
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    initial = {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}
    history.update_signal_history(_analysis(), initial, db)
    target_quote = {"quotes": {"EURUSD": {"bid": 1.1015, "ask": 1.1017}}}
    result = history.update_signal_history({}, target_quote, db)
    assert result["transition_count"] == 1
    assert result["transitions"][0]["status"] == "TP1"



def test_invalid_sell_stop_below_entry_is_not_published_to_signal_history(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    invalid = {"symbols": {"USDJPY": {"signals": [{
        "direction": "SELL", "entry": 162.173, "stop_loss": 161.691,
        "take_profits": [161.873, 161.663, 161.452],
        "cycle": "SCALP", "engine": "USDJPY-MEAN-REVERSION",
    }]}}}
    result = history.update_signal_history(
        invalid, {"quotes": {"USDJPY": {"bid": 162.16, "ask": 162.17}}}, db
    )
    assert result["created_count"] == 0
    assert history.list_signal_history(path=db)["total"] == 0


def test_legacy_invalid_sell_stop_is_quarantined_not_counted_as_sl(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    con = history._connect(db)
    raw = {"direction": "SELL", "entry": 162.173, "stop_loss": 161.691,
           "take_profits": [161.873, 161.663, 161.452]}
    con.execute(
        """INSERT INTO signals(id,created_ms,updated_ms,symbol,cycle,engine,direction,entry,
        stop_loss,take_profits_json,current_target,status,fingerprint,raw_json)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("legacy-false-sell-sl", 1_799_999_000, 1_799_999_500, "USDJPY", "SCALP",
         "USDJPY-MEAN-REVERSION", "SELL", 162.173, 161.691,
         json.dumps([161.873, 161.663, 161.452]), 0, "SL",
         "USDJPY|SCALP|USDJPY-MEAN-REVERSION|SELL", json.dumps(raw)),
    )
    con.commit()
    con.close()

    result = history.update_signal_history({}, {"quotes": {}}, db)
    assert result["transition_count"] == 1
    assert result["transitions"][0]["status"] == "INVALID_STOP_GEOMETRY"
    listed = history.list_signal_history(path=db)
    assert listed["items"][0]["status"] == "INVALID_STOP_GEOMETRY"
    assert listed["items"][0]["history_integrity"]["outcome_not_reconstructed"] is True



def test_non_actionable_meta_states_are_not_published_as_open_history(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    for state in ("WATCHLIST", "REVIEW", "REJECTED", "VETOED", "BLOCKED", "RESEARCH_ONLY"):
        db = str(tmp_path / f"{state.lower()}.sqlite3")
        analysis = _analysis()
        analysis["symbols"]["EURUSD"]["signals"][0]["meta_decision"] = {"state": state}
        result = history.update_signal_history(
            analysis, {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}, db
        )
        assert result["created_count"] == 0, state
        assert history.list_signal_history(path=db)["total"] == 0, state



def test_legacy_invalid_stop_with_recorded_win_is_quarantined_too(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    con = history._connect(db)
    raw = {"direction": "SELL", "entry": 162.173, "stop_loss": 161.691,
           "take_profits": [161.873, 161.663, 161.452]}
    con.execute(
        """INSERT INTO signals(id,created_ms,updated_ms,symbol,cycle,engine,direction,entry,
        stop_loss,take_profits_json,current_target,status,fingerprint,raw_json)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("legacy-false-sell-win", 1_799_999_000, 1_799_999_500, "USDJPY", "SCALP",
         "USDJPY-MEAN-REVERSION", "SELL", 162.173, 161.691,
         json.dumps([161.873, 161.663, 161.452]), 3, "TP3_DONE",
         "USDJPY|SCALP|USDJPY-MEAN-REVERSION|SELL", json.dumps(raw)),
    )
    con.commit()
    con.close()

    result = history.update_signal_history({}, {"quotes": {}}, db)
    assert result["transition_count"] == 1
    assert result["transitions"][0]["status"] == "INVALID_STOP_GEOMETRY"
    listed = history.list_signal_history(path=db)
    assert listed["items"][0]["status"] == "INVALID_STOP_GEOMETRY"
    assert listed["items"][0]["history_integrity"]["outcome_not_reconstructed"] is True
    stats = listed["engine_stats"][0]
    assert stats["invalid_geometry"] == 1
    assert stats["tp3_completed"] == 0
