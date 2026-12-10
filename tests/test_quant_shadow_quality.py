from app.quant_lab.shadow_quality import evaluate_shadow_quality


def test_shadow_quality_never_changes_or_filters_baseline_signals():
    signals = [
        {"engine": "SCALP", "direction": "BUY", "score": 70, "entry": 1.1},
        {"engine": "SWING", "direction": "BUY", "score": 60, "entry": 1.2},
        {"engine": "MULTI_DAY", "direction": "SELL", "score": 80, "entry": 1.3},
    ]
    analysis = {"symbols": {"EURUSD": {"signals": signals}}}
    before = [dict(x) for x in signals]
    result = evaluate_shadow_quality(analysis, {})
    assert analysis["symbols"]["EURUSD"]["signals"] == before
    item = result["symbols"]["EURUSD"]
    assert item["baseline_signal_count"] == 3
    assert len(item["annotations"]) == 3
    assert all(x["can_block_signal"] is False for x in item["annotations"])
    assert result["baseline_preserved"] is True
    assert result["can_block_or_modify_signals"] is False


def test_shadow_quality_handles_missing_scores_and_no_signals():
    result = evaluate_shadow_quality(
        {"symbols": {"EURUSD": {"signals": [{"direction": "BUY"}]},
                     "GBPUSD": {"signals": []}}}, {})
    assert result["symbols"]["EURUSD"]["annotations"][0]["diagnostic_score"] == 57.5
    assert result["symbols"]["GBPUSD"]["baseline_signal_count"] == 0


def test_opposing_engine_direction_is_diagnostic_only():
    result = evaluate_shadow_quality(
        {"symbols": {"EURUSD": {"signals": [
            {"engine": "A", "direction": "BUY", "score": 80},
            {"engine": "B", "direction": "SELL", "score": 80},
            {"engine": "C", "direction": "SELL", "score": 80},
        ]}}}, {})
    ann = result["symbols"]["EURUSD"]["annotations"]
    assert ann[0]["diagnostic_score"] < ann[1]["diagnostic_score"]
    assert len(ann) == 3
