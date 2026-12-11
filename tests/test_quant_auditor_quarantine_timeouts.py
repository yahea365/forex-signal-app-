from app.elia_v3_adapter import _apply_pair_eligibility_guard
from app.quant_lab.meta_controller import apply_meta_controller


def _candidate():
    return {
        "engine": "SWING", "cycle": "SWING", "motor_id": "USDJPY-TREND",
        "direction": "BUY", "entry": 155.123, "stop_loss": 155.023,
        "take_profits": [155.223, 155.323, 155.423],
        "score": 4.0, "uncertainty": 0.1,
    }


def test_usdjpy_candidate_is_quarantined_before_meta_acceptance():
    signal = _candidate()
    _apply_pair_eligibility_guard(signal, "USDJPY")
    symbols = {"USDJPY": {"signals": [signal]}}
    result = apply_meta_controller(symbols, {"quotes": {}}, 1_800_000_000_000, prior_signals={})
    decision = result["decisions"][0]
    assert decision["decision"] == "REJECTED"
    assert "USDJPY_CALCULATION_QUARANTINE" in decision["reason_codes"]
    assert symbols["USDJPY"]["signals"] == []
    assert signal["usd_jpy_eligibility"]["state"] == "QUARANTINED"
    assert result["execution_enabled"] is False


def test_usdjpy_guard_does_not_change_eurusd_or_gbpusd_candidates():
    for symbol in ("EURUSD", "GBPUSD"):
        signal = _candidate()
        _apply_pair_eligibility_guard(signal, symbol)
        assert "governance" not in signal
        assert "usd_jpy_eligibility" not in signal


def test_cycle_timeout_normalization_is_independent_for_three_horizons():
    from app.elia_v3_adapter import _cycle_timeout_for_signal
    assert _cycle_timeout_for_signal({"cycle": "SCALP"}) == ("SCALP", 90)
    assert _cycle_timeout_for_signal({"engine": "CORE-SWING"}) == ("SWING", 2880)
    assert _cycle_timeout_for_signal({"cycle": "MULTI_DAY"}) == ("MULTI_DAY", 10080)
