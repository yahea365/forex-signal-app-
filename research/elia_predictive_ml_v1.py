"""ELIA Predictive ML V1 — isolated research experiment.

Trains compact classifiers on causal M15 features and evaluates expanding-window
walk-forward forecasts against a no-change baseline. Uses bid/ask data so labels
and paper P&L include the observed spread. Research only: no production routing,
no order execution, and no claim that raw model scores are calibrated probabilities.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

BAR_MS = 15 * 60 * 1000
LABELS = (-1, 0, 1)  # SELL, WAIT, BUY
FEATURE_NAMES = (
    "ret_1", "ret_4", "ret_8", "ret_16",
    "vol_8", "vol_32", "drift_8_atr", "drift_32_atr",
    "efficiency_16", "range_atr", "body_range", "close_location",
    "spread_pips", "hour_sin", "hour_cos",
)


def _read_quotes(bid_path: str | Path, ask_path: str | Path) -> pd.DataFrame:
    bid = pd.read_csv(bid_path)
    ask = pd.read_csv(ask_path)
    required = ["timestamp", "open", "high", "low", "close"]
    for name, frame in (("bid", bid), ("ask", ask)):
        if not set(required).issubset(frame.columns):
            raise ValueError(f"{name} CSV missing required columns")
        frame = frame[required].copy()
        for col in required:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
        if frame[required].isna().any().any():
            raise ValueError(f"{name} CSV contains invalid numeric rows")
        if frame["timestamp"].duplicated().any():
            raise ValueError(f"{name} CSV contains duplicate timestamps")
        if (frame[["open", "high", "low", "close"]] <= 0).any().any():
            raise ValueError(f"{name} CSV contains non-positive prices")
        if (frame["high"] < frame[["open", "close", "low"]].max(axis=1)).any():
            raise ValueError(f"{name} CSV has invalid high values")
        if (frame["low"] > frame[["open", "close", "high"]].min(axis=1)).any():
            raise ValueError(f"{name} CSV has invalid low values")
        if name == "bid":
            bid = frame.rename(columns={c: f"bid_{c}" for c in required if c != "timestamp"})
        else:
            ask = frame.rename(columns={c: f"ask_{c}" for c in required if c != "timestamp"})
    merged = bid.merge(ask, on="timestamp", how="inner", validate="one_to_one")
    merged = merged.sort_values("timestamp").reset_index(drop=True)
    if len(merged) < 5000:
        raise ValueError(f"Too few aligned bid/ask candles: {len(merged)}")
    if (merged["ask_close"] <= merged["bid_close"]).any():
        raise ValueError("Ask must be greater than bid")
    return merged


def build_samples(frame: pd.DataFrame, horizon_bars: int, pip_size: float,
                  extra_cost_pips: float = 0.10, lookback: int = 32):
    """Build causal features and economically labelled BUY/WAIT/SELL targets.

    Samples crossing missing/non-M15 intervals are excluded. Target labels use
    executable bid/ask closes, so spread is already included in net movement.
    """
    if horizon_bars < 1 or pip_size <= 0 or extra_cost_pips < 0:
        raise ValueError("Invalid horizon or cost parameters")
    ts = frame["timestamp"].to_numpy(dtype=np.int64)
    bo = frame[["bid_open", "bid_high", "bid_low", "bid_close"]].to_numpy(float)
    ao = frame[["ask_open", "ask_high", "ask_low", "ask_close"]].to_numpy(float)
    mid = (bo + ao) / 2.0
    close = mid[:, 3]
    spread = (ao[:, 3] - bo[:, 3]) / pip_size
    logret = np.zeros(len(close), dtype=float)
    logret[1:] = np.diff(np.log(close))
    tr = np.zeros(len(close), dtype=float)
    tr[1:] = np.maximum.reduce([
        mid[1:, 1] - mid[1:, 2],
        np.abs(mid[1:, 1] - close[:-1]),
        np.abs(mid[1:, 2] - close[:-1]),
    ])
    features, labels, meta = [], [], []
    last = len(frame) - horizon_bars
    for i in range(lookback, last):
        past_ts = ts[i-lookback:i+1]
        future_ts = ts[i:i+horizon_bars+1]
        if not np.all(np.diff(past_ts) == BAR_MS):
            continue
        if not np.all(np.diff(future_ts) == BAR_MS):
            continue
        atr = float(np.mean(tr[i-14:i+1]))
        if not np.isfinite(atr) or atr <= 1e-12:
            continue
        def ret(n):
            return float(np.log(close[i] / close[i-n]))
        vol8 = float(np.std(logret[i-7:i+1], ddof=0))
        vol32 = float(np.std(logret[i-31:i+1], ddof=0))
        drift8 = (close[i] - close[i-8]) / atr
        drift32 = (close[i] - close[i-32]) / atr
        path16 = float(np.sum(np.abs(np.diff(close[i-16:i+1]))))
        efficiency = abs(close[i] - close[i-16]) / path16 if path16 > 0 else 0.0
        bar_range = max(mid[i, 1] - mid[i, 2], 1e-12)
        body_range = (mid[i, 3] - mid[i, 0]) / bar_range
        close_location = (mid[i, 3] - mid[i, 2]) / bar_range
        hour = ((int(ts[i]) // 3_600_000) % 24) + ((int(ts[i]) % 3_600_000) / 3_600_000)
        angle = 2.0 * np.pi * hour / 24.0
        row = [
            ret(1), ret(4), ret(8), ret(16), vol8, vol32,
            drift8, drift32, efficiency, bar_range / atr,
            body_range, close_location, float(spread[i]),
            float(np.sin(angle)), float(np.cos(angle)),
        ]
        if not np.all(np.isfinite(row)):
            continue
        # Long: buy at current ask, exit at future bid.
        # Short: sell at current bid, cover at future ask.
        buy_net = (bo[i+horizon_bars, 3] - ao[i, 3]) / pip_size - extra_cost_pips
        sell_net = (bo[i, 3] - ao[i+horizon_bars, 3]) / pip_size - extra_cost_pips
        if max(buy_net, sell_net) <= 0.15:
            target = 0
        elif buy_net >= sell_net:
            target = 1
        else:
            target = -1
        features.append(row)
        labels.append(target)
        meta.append((int(ts[i]), float(buy_net), float(sell_net), float(spread[i])))
    if not features:
        raise ValueError("No valid samples after timestamp continuity checks")
    return np.asarray(features, dtype=float), np.asarray(labels, dtype=int), meta


def _aligned_proba(model, x):
    raw = model.predict_proba(x)
    out = np.zeros((len(x), 3), dtype=float)
    for j, cls in enumerate(model.classes_):
        out[:, LABELS.index(int(cls))] = raw[:, j]
    return out


def _make_models():
    return {
        "logistic": make_pipeline(
            StandardScaler(),
            LogisticRegression(C=0.25, max_iter=500, solver="lbfgs", random_state=17),
        ),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            learning_rate=0.06, max_iter=100, max_leaf_nodes=15,
            min_samples_leaf=60, l2_regularization=2.0, random_state=17,
        ),
    }


def _metrics(y_true, y_pred, proba, meta, threshold=0.55, horizon_bars=1):
    pmax = proba.max(axis=1)
    # A model probability is used only as a research filter, not advertised as
    # a calibrated win probability. No trade when the predicted class is WAIT.
    take = (pmax >= threshold) & (y_pred != 0)
    pnl = []
    next_free_ts = -1
    for k, (ts, buy_net, sell_net, _spread) in enumerate(meta):
        if not take[k] or ts < next_free_ts:
            continue
        value = buy_net if y_pred[k] == 1 else sell_net
        pnl.append(float(value))
        next_free_ts = ts + horizon_bars * BAR_MS
    pnl_arr = np.asarray(pnl, dtype=float)
    wins = pnl_arr[pnl_arr > 0]
    losses = pnl_arr[pnl_arr < 0]
    gross_win = float(wins.sum()) if len(wins) else 0.0
    gross_loss = float(-losses.sum()) if len(losses) else 0.0
    equity = np.cumsum(pnl_arr) if len(pnl_arr) else np.asarray([])
    peak = np.maximum.accumulate(np.r_[0.0, equity])[1:] if len(equity) else equity
    drawdown = peak - equity if len(equity) else equity
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "macro_f1": float(f1_score(y_true, y_pred, labels=list(LABELS), average="macro", zero_division=0)),
        "multiclass_brier": float(np.mean(np.sum((proba - np.eye(3)[[LABELS.index(int(y)) for y in y_true]])**2, axis=1))),
        "trades": int(len(pnl_arr)),
        "win_rate": float(np.mean(pnl_arr > 0)) if len(pnl_arr) else None,
        "net_pips": float(pnl_arr.sum()) if len(pnl_arr) else 0.0,
        "avg_net_pips": float(pnl_arr.mean()) if len(pnl_arr) else None,
        "profit_factor": float(gross_win / gross_loss) if gross_loss > 0 else (None if gross_win == 0 else "INF"),
        "max_drawdown_pips": float(drawdown.max()) if len(drawdown) else 0.0,
        "threshold": threshold,
    }


def walk_forward_evaluate(x, y, meta, horizon_bars: int,
                          initial_train_fraction=0.55, test_block_fraction=0.10,
                          folds=4, confidence_threshold=0.55):
    """Expanding-window evaluation with a horizon-sized purge before each test."""
    n = len(y)
    all_results = {}
    fold_edges = []
    for k in range(folds):
        start = int(n * (initial_train_fraction + k * test_block_fraction))
        end = min(n, int(n * (initial_train_fraction + (k+1) * test_block_fraction)))
        if end <= start:
            continue
        test_ts = meta[start][0]
        purge_ms = horizon_bars * BAR_MS
        train_idx = np.asarray([i for i in range(start) if meta[i][0] < test_ts - purge_ms], dtype=int)
        test_idx = np.arange(start, end, dtype=int)
        if len(train_idx) < 3000 or len(test_idx) < 100:
            continue
        if len(np.unique(y[train_idx])) < 2:
            continue
        fold_edges.append({"train": int(len(train_idx)), "test": int(len(test_idx))})
        for name, model in _make_models().items():
            model.fit(x[train_idx], y[train_idx])
            pred = model.predict(x[test_idx]).astype(int)
            proba = _aligned_proba(model, x[test_idx])
            result = all_results.setdefault(name, {"y": [], "pred": [], "proba": [], "meta": []})
            result["y"].extend(y[test_idx].tolist())
            result["pred"].extend(pred.tolist())
            result["proba"].extend(proba.tolist())
            result["meta"].extend([meta[i] for i in test_idx])
        # Transparent one-feature momentum benchmark: normalized 8-bar drift.
        # This is intentionally simple and does not use a fitted model.
        momentum_pred = np.where(x[test_idx, 6] > 0.20, 1,
                                 np.where(x[test_idx, 6] < -0.20, -1, 0)).astype(int)
        momentum_proba = np.full((len(test_idx), 3), 0.10, dtype=float)
        momentum_proba[np.arange(len(test_idx)), [LABELS.index(int(v)) for v in momentum_pred]] = 0.80
        momentum = all_results.setdefault("simple_momentum", {"y": [], "pred": [], "proba": [], "meta": []})
        momentum["y"].extend(y[test_idx].tolist())
        momentum["pred"].extend(momentum_pred.tolist())
        momentum["proba"].extend(momentum_proba.tolist())
        momentum["meta"].extend([meta[i] for i in test_idx])
    summary = {}
    for name, result in all_results.items():
        yy = np.asarray(result["y"], dtype=int)
        pp = np.asarray(result["pred"], dtype=int)
        probs = np.asarray(result["proba"], dtype=float)
        mm = result["meta"]
        summary[name] = _metrics(yy, pp, probs, mm, confidence_threshold, horizon_bars)
    # No-change/random-walk benchmark: forecast no directional move (WAIT).
    # This is intentionally difficult to beat on noisy short-horizon FX labels.
    if all_results:
        yy = np.asarray(next(iter(all_results.values()))["y"], dtype=int)
        wait_pred = np.zeros(len(yy), dtype=int)
        wait_prob = np.tile([0.0, 1.0, 0.0], (len(yy), 1))
        summary["no_change_wait"] = _metrics(
            yy, wait_pred, wait_prob,
            next(iter(all_results.values()))["meta"], confidence_threshold, horizon_bars
        )
    return {"folds": fold_edges, "metrics": summary, "test_samples": sum(x["test"] for x in fold_edges)}


def run_pair(pair: str, bid_path: str, ask_path: str, pip_size: float):
    frame = _read_quotes(bid_path, ask_path)
    horizons = {"30m": 2, "4h": 16, "24h": 96}
    output = {"pair": pair, "aligned_bars": int(len(frame)), "start": int(frame.timestamp.min()),
              "end": int(frame.timestamp.max()), "horizons": {}}
    for name, bars in horizons.items():
        x, y, meta = build_samples(frame, bars, pip_size)
        output["horizons"][name] = {
            "samples": int(len(y)),
            "class_distribution": {
                "SELL": float(np.mean(y == -1)), "WAIT": float(np.mean(y == 0)),
                "BUY": float(np.mean(y == 1)),
            },
            **walk_forward_evaluate(x, y, meta, bars),
        }
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="history")
    parser.add_argument("--output", default="elia_predictive_ml_v1_report.json")
    args = parser.parse_args()
    root = Path(args.data_dir)
    configs = {
        "EURUSD": ("eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv", "eurusd-m15-ask-2y.csv", 0.0001),
        "GBPUSD": ("gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv", "gbpusd-m15-ask-2y.csv", 0.0001),
    }
    report = {"experiment": "ELIA Predictive ML V1", "research_only": True,
              "probabilities_calibrated": False, "cost_model": "observed bid/ask spread + 0.10 pip extra round-trip",
              "feature_names": list(FEATURE_NAMES), "pairs": {}}
    for pair, (bid, ask, pip) in configs.items():
        report["pairs"][pair] = run_pair(pair, root / bid, root / ask, pip)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
