from app.quant_lab.swing_research import (
    build_meta_label_dataset,
    evaluate_swing_shadow,
    fit_volatility_hmm,
    triple_barrier_label,
)


def _bars(count=100, start=1.1000, step=0.0002):
    rows = []
    price = start
    for i in range(count):
        close = price + step
        rows.append({
            "ts": (i + 1) * 3_600_000,
            "open": price,
            "high": max(price, close) + 0.0001,
            "low": min(price, close) - 0.0001,
            "close": close,
            "complete": True,
        })
        price = close
    return rows


def test_hmm_returns_normalized_three_state_volatility_probabilities():
    bars = _bars(120)
    returns = [0.0001] * 119
    import math
    result = fit_volatility_hmm([math.log(abs(x)) for x in returns])
    assert result["state"] == "READY"
    assert set(result["probabilities"]) == {"LOW_VOL", "NORMAL_VOL", "HIGH_VOL"}
    assert abs(sum(result["probabilities"].values()) - 1.0) < 1e-5


def test_triple_barrier_marks_same_bar_double_touch_ambiguous():
    bars = _bars(60)
    # Force both barriers to be touched on the entry candle.
    bars[31]["high"] = bars[31]["open"] + 0.01
    bars[31]["low"] = bars[31]["open"] - 0.01
    result = triple_barrier_label(bars, 30, "BUY", pt_atr=1.0, sl_atr=1.0)
    assert result["label"] == "AMBIGUOUS"
    assert result["reason"] == "both_barriers_touched_inside_same_OHLC_bar"


def test_triple_barrier_uses_next_bar_open_as_entry_and_future_target():
    bars = _bars(80, step=0.001)
    result = triple_barrier_label(bars, 30, "BUY", pt_atr=0.5, sl_atr=2.0, max_holding_bars=5)
    assert result["entry"] == bars[31]["open"]
    assert result["label"] == "POSITIVE"
    assert result["barrier"] == "TAKE_PROFIT"


def test_meta_label_dataset_is_explicitly_research_only_and_two_class():
    bars = _bars(180, step=0.0005)
    candidates = [{"signal_index": i, "direction": "BUY", "confidence": 0.7}
                  for i in range(35, 130, 3)]
    result = build_meta_label_dataset(
        bars, candidates, pt_atr=0.5, sl_atr=2.0, max_holding_bars=5
    )
    assert result["training_status"] == "NOT_TRAINED"
    assert result["execution_enabled"] is False
    assert result["can_block_or_modify_signals"] is False
    assert result["samples"] > 0


def test_swing_shadow_never_modifies_baseline_signal_list():
    signals = [{"direction": "BUY", "entry": 1.1}]
    analysis = {"symbols": {"EURUSD": {"signals": signals}}}
    snapshot = {"bars": {"EURUSD": {"H1": _bars(120), "H4": []}, "GBPUSD": {"H1": []}}}
    result = evaluate_swing_shadow(analysis, snapshot)
    assert analysis["symbols"]["EURUSD"]["signals"] == signals
    assert result["baseline_signals_modified"] is False
    assert result["execution_enabled"] is False
