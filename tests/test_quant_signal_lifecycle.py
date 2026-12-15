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


def test_invalid_sell_stop_below_entry_is_archived_as_quarantined(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    invalid = {"symbols": {"USDJPY": {"signals": [{
        "direction": "SELL", "entry": 161.910, "stop_loss": 161.698,
        "take_profits": [161.669, 161.500, 161.331],
        "cycle": "SCALP", "engine": "USDJPY-MEAN-REVERSION",
    }]}}}
    result = history.update_signal_history(invalid, {"quotes": {"USDJPY": {"bid": 161.80, "ask": 161.81}}}, db)
    assert result["created_count"] == 1
    listed = history.list_signal_history(path=db)
    assert listed["total"] == 1
    assert listed["items"][0]["status"] == "INVALID_STOP_GEOMETRY"
    assert listed["items"][0]["history_integrity"]["outcome_not_reconstructed"] is True


def test_legacy_false_sell_stop_loss_is_quarantined_not_counted_as_loss(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    con = history._connect(db)
    raw = {"direction": "SELL", "entry": 161.910, "stop_loss": 161.698,
           "take_profits": [161.669, 161.500, 161.331]}
    con.execute(
        """INSERT INTO signals(id,created_ms,updated_ms,symbol,cycle,engine,direction,entry,
        stop_loss,take_profits_json,current_target,status,fingerprint,raw_json)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("legacy-usdjpy-false-sl", 1_799_999_000, 1_799_999_500, "USDJPY", "SCALP",
         "USDJPY-MEAN-REVERSION", "SELL", 161.910, 161.698,
         json.dumps([161.669, 161.500, 161.331]), 0, "SL",
         "USDJPY|SCALP|USDJPY-MEAN-REVERSION|SELL", json.dumps(raw)),
    )
    con.commit()
    con.close()

    result = history.update_signal_history({}, {"quotes": {"USDJPY": {"bid": 161.70, "ask": 161.71}}}, db)
    assert result["transition_count"] == 1
    assert result["transitions"][0]["status"] == "INVALID_STOP_GEOMETRY"
    listed = history.list_signal_history(path=db)
    assert listed["items"][0]["status"] == "INVALID_STOP_GEOMETRY"
    stats = next(x for x in listed["engine_stats"] if x["motor_id"] == "CORE-SCALP")
    assert stats["stop_losses"] == 0
    assert stats["invalid_stop_geometry"] == 1
    assert listed["items"][0]["history_integrity"]["outcome_not_reconstructed"] is True


def test_exit_committee_cannot_loosen_sell_stop(tmp_path, monkeypatch):
    from app.quant_lab import exit_committee as committee

    monkeypatch.setattr(
        committee, "evaluate_exit_committee",
        lambda *args, **kwargs: {
            "version": "test", "state": "UPDATE", "action": "MOVE_STOP",
            "action_label_fa": "test stop", "components": {
                "atr_chandelier": {"candidate_stop": 1.1200}
            }, "execution_enabled": False, "broker_order_sent": False,
        },
    )
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    analysis = {"symbols": {"EURUSD": {"signals": [{
        "direction": "SELL", "entry": 1.1000, "stop_loss": 1.1100,
        "take_profits": [1.0990, 1.0980], "cycle": "SCALP", "engine": "CORE_1",
    }]}}}
    history.update_signal_history(analysis, {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}, db)
    history.update_signal_history({}, {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}, db)
    listed = history.list_signal_history(path=db)
    assert listed["items"][0]["stop_loss"] == 1.1100


def test_issued_signal_with_invalid_stop_is_archived_not_silently_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    invalid = {"symbols": {"USDJPY": {"signals": [{
        "direction": "SELL", "entry": 161.910, "stop_loss": 161.698,
        "take_profits": [161.669, 161.500, 161.331],
        "cycle": "SCALP", "engine": "USDJPY-MEAN-REVERSION",
    }]}}}
    result = history.update_signal_history(
        invalid, {"quotes": {"USDJPY": {"bid": 161.80, "ask": 161.81}}}, db
    )
    assert result["created_count"] == 1
    listed = history.list_signal_history(path=db)
    assert listed["total"] == 1
    assert listed["items"][0]["status"] == "INVALID_STOP_GEOMETRY"
    assert listed["items"][0]["history_integrity"]["outcome_not_reconstructed"] is True
    assert listed["items"][0]["initial_stop_loss"] == 161.698


def test_clear_all_history_removes_signals_events_and_scans_only(tmp_path):
    db = str(tmp_path / "signals.sqlite3")
    initial = {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}
    history.update_signal_history(_analysis(), initial, db)
    history.record_scan(
        {"status": "SIGNALS", "symbols": {"EURUSD": {"signals": [{}]}}},
        initial, "scan-1", db
    )
    before = history.clear_all_history(db)
    assert before == {"signals": 1, "events": 0, "scans": 1}
    assert history.list_signal_history(path=db)["total"] == 0
    assert history.list_scan_history(path=db)["total"] == 0


def test_distinct_scalp_signals_are_archived_without_time_cooldown(tmp_path, monkeypatch):
    clock = {"now": 1_800_000_000}
    monkeypatch.setattr(history.time, "time", lambda: clock["now"])
    db = str(tmp_path / "signals.sqlite3")
    first = _analysis()
    history.update_signal_history(first, {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}, db)
    clock["now"] += 1_000
    second = {"symbols": {"EURUSD": {"signals": [{
        "direction": "BUY", "entry": 1.1005, "stop_loss": 1.0905,
        "take_profits": [1.1015, 1.1025, 1.1035],
        "cycle": "SCALP", "engine": "CORE_1",
    }]}}}
    result = history.update_signal_history(second, {"quotes": {"EURUSD": {"bid": 1.1004, "ask": 1.1006}}}, db)
    assert result["created_count"] == 1
    assert history.list_signal_history(path=db)["total"] == 2


def test_trailing_stop_candidate_must_remain_behind_executable_quote(tmp_path, monkeypatch):
    import app.quant_lab.exit_committee as committee
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    history.update_signal_history(_analysis(), {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}, db)
    def fake_exit(*args, **kwargs):
        return {"version": "test", "state": "TRAIL", "action": "TRAIL_STOP",
                "components": {"atr_chandelier": {"candidate_stop": 1.1001}},
                "execution_enabled": False}
    monkeypatch.setattr(committee, "evaluate_exit_committee", fake_exit)
    history.update_signal_history({}, {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}, db)
    item = history.list_signal_history(path=db)["items"][0]
    assert item["stop_loss"] == 1.0900
    assert item["trailing_stop"]["updates_count"] == 0



def test_tp1_touch_creates_explicit_trailing_recommendation_event(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    initial = {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}
    history.update_signal_history(_analysis(), initial, db)
    target_quote = {"quotes": {"EURUSD": {"bid": 1.1015, "ask": 1.1017}}}
    result = history.update_signal_history({}, target_quote, db)
    assert result["transitions"][0]["status"] == "TP1"
    recommendation = next(x for x in result["exit_events"]
                          if x["event"] == "TP1_TRAILING_RECOMMENDATION")
    assert recommendation["details"]["manual_confirmation_required"] is True
    assert recommendation["details"]["execution_enabled"] is False
    listed = history.list_signal_history(path=db)
    assert any(e["event"] == "TP1_TRAILING_RECOMMENDATION" for e in listed["events"])


def test_independent_scalp_engine_signal_is_archived_in_unified_history(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    analysis = {"symbols": {}, "scalping": {"symbols": {"EURUSD": {
        "decision": {"action": "SELL", "decision_id": "scalp-123", "confidence": 0.81,
                     "target": {"entry": 1.1000, "direction": "SELL",
                                "sl_price": 1.1010, "tp_price": 1.0980},
                     "reason_codes": ["TEST"]}
    }}}}
    result = history.update_signal_history(
        analysis, {"quotes": {"EURUSD": {"bid": 1.0999, "ask": 1.1001}}}, db
    )
    assert result["created_count"] == 1
    item = history.list_signal_history(path=db)["items"][0]
    assert item["cycle"] == "SCALP"
    assert item["engine"] == "SCALP-INDEPENDENT"
    assert item["direction"] == "SELL"
    assert item["take_profits"] == [1.0980]
