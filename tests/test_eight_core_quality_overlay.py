from app.elia_eight_core import attach_eight_core


def _snapshot():
    return {"bars": {"EURUSD": {"M15": []}, "GBPUSD": {"M15": []}}}


def test_eight_core_overlay_is_advisory_and_does_not_create_signals():
    symbols = {"EURUSD": {"signals": [], "engine_diagnostics": {}}}
    result = attach_eight_core(
        symbols, _snapshot(),
        {"ready": False, "trend": "UNKNOWN", "reason": "missing"},
        {"EURUSD": {"ready": False, "state": {"status": "unknown"}}},
    )
    item = symbols["EURUSD"]
    eight = item["eight_core"]
    assert eight["core_count"] == 8
    assert eight["connected_core_count"] == 8
    assert len(eight["cores"]) == 8
    overlay = eight["quality_overlay"]
    assert overlay["directional_research_vote_enabled"] is False
    assert overlay["nonlinear_signal_block_enabled"] is False
    assert overlay["nonlinear_predictability"]["trade_gate"] == "NOT_APPLIED"
    assert item["signals"] == []
    assert eight["execution_enabled"] is False
    assert result["execution_enabled"] is False
