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



def test_tp1_event_is_attached_to_signal_and_persists(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    initial = {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}
    history.update_signal_history(_analysis(), initial, db)
    target_quote = {"quotes": {"EURUSD": {"bid": 1.1015, "ask": 1.1017}}}
    history.update_signal_history({}, target_quote, db)
    item = history.list_signal_history(path=db)["items"][0]
    assert item["lifecycle_events"][0]["message"] == "لمس هدف اول"
    assert item["lifecycle_events"][0]["event"] == "TP1_TOUCHED"
    # A new DB connection simulates app/server restart; event remains durable.
    restarted = history.list_signal_history(path=db)["items"][0]
    assert restarted["lifecycle_events"][0]["message"] == "لمس هدف اول"


def test_trailing_event_records_only_a_real_safe_persisted_stop_and_is_idempotent(tmp_path, monkeypatch):
    from app.quant_lab import exit_committee as committee

    monkeypatch.setattr(
        committee, "evaluate_exit_committee",
        lambda *args, **kwargs: {
            "version": "test", "state": "HOLD", "action": "HOLD",
            "components": {"atr_chandelier": {"candidate_stop": 1.0950}},
            "execution_enabled": False, "broker_order_sent": False,
        },
    )
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    history.update_signal_history(_analysis(), {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}, db)
    quote = {"quotes": {"EURUSD": {"bid": 1.1010, "ask": 1.1012}}}
    history.update_signal_history({}, quote, db)
    history.update_signal_history({}, quote, db)
    item = history.list_signal_history(path=db)["items"][0]
    trailing = [e for e in item["lifecycle_events"] if e["event"] == "TRAILING_STOP_MOVED"]
    assert item["stop_loss"] == 1.0950
    assert len(trailing) == 1
    assert trailing[0]["message"] == "تریلینگ و انتقال حد ضرر به 1.09500"


def test_unsafe_trailing_candidate_is_not_saved_or_reported(tmp_path, monkeypatch):
    from app.quant_lab import exit_committee as committee

    monkeypatch.setattr(
        committee, "evaluate_exit_committee",
        lambda *args, **kwargs: {
            "version": "test", "state": "HOLD", "action": "HOLD",
            "components": {"atr_chandelier": {"candidate_stop": 1.1020}},
            "execution_enabled": False, "broker_order_sent": False,
        },
    )
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    history.update_signal_history(_analysis(), {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}, db)
    history.update_signal_history({}, {"quotes": {"EURUSD": {"bid": 1.1010, "ask": 1.1012}}}, db)
    item = history.list_signal_history(path=db)["items"][0]
    assert item["stop_loss"] == 1.0900
    assert not [e for e in item["lifecycle_events"] if e["event"] == "TRAILING_STOP_MOVED"]


def test_stop_loss_touch_event_is_persisted(tmp_path, monkeypatch):
    monkeypatch.setattr(history.time, "time", lambda: 1_800_000_000)
    db = str(tmp_path / "signals.sqlite3")
    history.update_signal_history(_analysis(), {"quotes": {"EURUSD": {"bid": 1.1000, "ask": 1.1002}}}, db)
    history.update_signal_history({}, {"quotes": {"EURUSD": {"bid": 1.0890, "ask": 1.0892}}}, db)
    item = history.list_signal_history(path=db)["items"][0]
    assert item["status"] == "SL"
    assert any(e["event"] == "STOP_LOSS_TOUCHED" and e["message"] == "لمس حد ضرر"
               for e in item["lifecycle_events"])
