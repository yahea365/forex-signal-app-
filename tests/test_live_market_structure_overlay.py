from copy import deepcopy

from app.elia_v3_adapter import _apply_market_structure_levels


def _signal(direction="BUY"):
    if direction == "BUY":
        return {
            "cycle": "SWING", "direction": "BUY", "entry": 1.1000,
            "stop_loss": 1.0980, "take_profits": [1.1020, 1.1040, 1.1060],
        }
    return {
        "cycle": "SWING", "direction": "SELL", "entry": 1.1000,
        "stop_loss": 1.1020, "take_profits": [1.0980, 1.0960, 1.0940],
    }


def test_structural_levels_apply_only_after_geometry_and_spread_guards():
    signal = _signal("BUY")
    review = {
        "cycle": "SWING", "direction": "BUY", "entry_price": 1.1000,
        "structural_stop_candidate": 1.0982,
        "next_structure_target_candidate": 1.1025,
    }
    result = _apply_market_structure_levels(signal, review, 0.0001, "EURUSD")
    assert result["market_structure_live_overlay"]["state"] == "APPLIED"
    assert result["stop_loss"] == 1.0982
    assert result["take_profits"] == [1.1025, 1.1040, 1.1060]
    assert result["direction"] == "BUY"
    assert result["entry"] == 1.1000
    assert result["market_structure_live_overlay"]["execution_enabled"] is False


def test_structural_overlay_preserves_original_levels_when_risk_expands_too_far():
    signal = _signal("BUY")
    original = deepcopy(signal)
    review = {
        "cycle": "SWING", "direction": "BUY", "entry_price": 1.1000,
        "structural_stop_candidate": 1.0970,
        "next_structure_target_candidate": 1.1040,
    }
    result = _apply_market_structure_levels(signal, review, 0.0001, "EURUSD")
    assert result["market_structure_live_overlay"]["state"] == "NOT_APPLIED"
    assert result["market_structure_live_overlay"]["reason"] == "STRUCTURAL_RISK_OUTSIDE_75_125_PERCENT"
    assert result["stop_loss"] == original["stop_loss"]
    assert result["take_profits"] == original["take_profits"]


def test_structural_overlay_supports_sell_geometry():
    signal = _signal("SELL")
    review = {
        "cycle": "SWING", "direction": "SELL", "entry_price": 1.1000,
        "structural_stop_candidate": 1.1018,
        "next_structure_target_candidate": 1.0975,
    }
    result = _apply_market_structure_levels(signal, review, 0.0001, "EURUSD")
    assert result["market_structure_live_overlay"]["state"] == "APPLIED"
    assert result["stop_loss"] == 1.1018
    assert result["take_profits"] == [1.0975, 1.0960, 1.0940]


def test_structural_overlay_never_uses_target_inside_spread_budget():
    signal = _signal("BUY")
    original = deepcopy(signal)
    review = {
        "cycle": "SWING", "direction": "BUY", "entry_price": 1.1000,
        "structural_stop_candidate": 1.0980,
        "next_structure_target_candidate": 1.1021,
    }
    result = _apply_market_structure_levels(signal, review, 0.0010, "EURUSD")
    assert result["market_structure_live_overlay"]["state"] == "NOT_APPLIED"
    assert result["market_structure_live_overlay"]["reason"] == "STRUCTURAL_TARGET_TOO_CLOSE_TO_SPREAD"
    assert result["stop_loss"] == original["stop_loss"]
    assert result["take_profits"] == original["take_profits"]
