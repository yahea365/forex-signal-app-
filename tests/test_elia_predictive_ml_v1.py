from types import SimpleNamespace
import numpy as np
import pandas as pd
import pytest

from research.elia_predictive_ml_v1 import BAR_MS, build_samples, _read_quotes


def synthetic_frame(n=180, drift=0.00004, spread=0.00012):
    ts = np.arange(n, dtype=np.int64) * BAR_MS + 1_700_000_000_000
    close = 1.10 + np.arange(n) * drift + 0.00015 * np.sin(np.arange(n) / 3)
    rows = {
        "timestamp": ts,
        "bid_open": close - spread / 2,
        "bid_high": close + 0.00012 - spread / 2,
        "bid_low": close - 0.00012 - spread / 2,
        "bid_close": close - spread / 2,
        "ask_open": close + spread / 2,
        "ask_high": close + 0.00012 + spread / 2,
        "ask_low": close - 0.00012 + spread / 2,
        "ask_close": close + spread / 2,
    }
    return pd.DataFrame(rows)


def test_build_samples_returns_finite_causal_feature_matrix():
    frame = synthetic_frame()
    x, y, meta = build_samples(frame, horizon_bars=4, pip_size=0.0001)
    assert x.shape[1] == 15
    assert len(x) == len(y) == len(meta)
    assert np.isfinite(x).all()
    assert set(np.unique(y)).issubset({-1, 0, 1})


def test_future_gap_samples_are_excluded():
    frame = synthetic_frame()
    frame.loc[90:, "timestamp"] += 2 * BAR_MS
    x, y, meta = build_samples(frame, horizon_bars=4, pip_size=0.0001)
    assert len(x) < len(frame) - 40


def test_transaction_cost_can_turn_directional_target_into_wait():
    frame = synthetic_frame(n=220, drift=0.00003, spread=0.00008)
    _, low_cost, _ = build_samples(frame, horizon_bars=4, pip_size=0.0001, extra_cost_pips=0.0)
    _, high_cost, _ = build_samples(frame, horizon_bars=4, pip_size=0.0001, extra_cost_pips=20.0)
    assert np.all(high_cost == 0)
    assert np.any(low_cost != 0)


def test_quote_ingestion_rejects_bad_spread(tmp_path):
    bid = synthetic_frame(n=5100)
    ask = bid.copy()
    for col in ("ask_open", "ask_high", "ask_low", "ask_close"):
        ask[col] -= 0.0003
    bid_path, ask_path = tmp_path / "bid.csv", tmp_path / "ask.csv"
    bid[["timestamp", "bid_open", "bid_high", "bid_low", "bid_close"]].rename(
        columns={c: c.replace("bid_", "") for c in ["bid_open", "bid_high", "bid_low", "bid_close"]}
    ).to_csv(bid_path, index=False)
    ask[["timestamp", "ask_open", "ask_high", "ask_low", "ask_close"]].rename(
        columns={c: c.replace("ask_", "") for c in ["ask_open", "ask_high", "ask_low", "ask_close"]}
    ).to_csv(ask_path, index=False)
    with pytest.raises(ValueError, match="Ask must be greater than bid"):
        _read_quotes(bid_path, ask_path)
