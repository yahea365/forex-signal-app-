from app.quant_lab.meta_controller import apply_meta_controller


def _sig(direction="BUY", entry=1.1000, stop=1.0980, targets=None):
    return {"direction": direction, "cycle": "SCALP", "engine": "CORE",
            "entry": entry, "stop_loss": stop,
            "take_profits": targets or ([1.1020, 1.1040, 1.1060] if direction == "BUY"
                                        else [1.0980, 1.0960, 1.0940])}


def test_invalid_stop_is_vetoed_and_preserved_in_decisions():
    symbols = {"EURUSD": {"signals": [_sig(stop=1.1010)]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000)
    assert result["summary"]["vetoed"] == 1
    assert symbols["EURUSD"]["signals"] == []
    assert result["decisions"][0]["reason_codes"] == ["INVALID_STOP"]


def test_news_context_does_not_create_blanket_veto():
    signal = _sig()
    signal["governance"] = {"warnings": ["UNRESOLVED_HIGH_IMPACT_RELEASE"]}
    symbols = {"EURUSD": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1000)
    assert result["summary"]["review"] == 1
    assert len(symbols["EURUSD"]["signals"]) == 1


def test_hidden_self_hedge_vetoes_both_candidates():
    symbols = {"EURUSD": {"signals": [
        _sig("BUY", 1.07929, 1.0780, [1.0810, 1.0820, 1.0830]),
        _sig("SELL", 1.07924, 1.0800, [1.0780, 1.0770, 1.0760]),
    ]}}
    result = apply_meta_controller(symbols, {"quotes": {
        "EURUSD": {"bid": 1.07920, "ask": 1.07925}
    }}, 1000)
    assert result["summary"]["vetoed"] == 2
    assert symbols["EURUSD"]["signals"] == []


def test_signal_ledger_persists_vetoed_and_accepted_candidates(tmp_path):
    from app.quant_lab.auto_signal_history import record_signal_decisions, list_signal_history
    analysis = {"meta_governance": {"decisions": [
        {"symbol": "EURUSD", "candidate_index": 0, "motor_id": "CORE-SCALP",
         "direction": "BUY", "entry": 1.1, "decision": "VETOED",
         "reason_codes": ["INVALID_STOP"]},
        {"symbol": "GBPUSD", "candidate_index": 1, "motor_id": "Q-MOE",
         "direction": "SELL", "entry": 1.25, "decision": "ACCEPTED",
         "reason_codes": []},
    ]}, "symbols": {"EURUSD": {"blocked_reasons": ["INSUFFICIENT_M5_HISTORY"]}}}
    db = str(tmp_path / "ledger.sqlite3")
    result = record_signal_decisions(analysis, "scan-001", db)
    assert result["recorded"] == 2
    assert result["vetoed"] == 1
    assert result["engine_blocked_recorded"] == 1
    history = list_signal_history(path=db)
    assert {event["event"] for event in history["events"]} == {"VETOED", "META_ACCEPTED", "ENGINE_BLOCKED"}
