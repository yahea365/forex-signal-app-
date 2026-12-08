"""ELIA Predictive Brain V2: purged walk-forward + chronological temperature calibration.

Research-only. This layer does not place orders and does not connect to the app.
It reuses the audited V1 causal feature/label builder, but reserves a chronological
calibration slice inside each training window. Calibration never sees test labels.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    from research.elia_predictive_ml_v1 import (
        LABELS, _aligned_proba, _metrics, _read_quotes, build_samples,
    )
except ModuleNotFoundError:
    # Direct script execution places the research/ directory on sys.path.
    from elia_predictive_ml_v1 import (
        LABELS, _aligned_proba, _metrics, _read_quotes, build_samples,
    )


def temperature_scale(probabilities: np.ndarray, temperature: float) -> np.ndarray:
    """Apply one scalar temperature to multiclass probabilities."""
    p = np.clip(np.asarray(probabilities, dtype=float), 1e-9, 1.0)
    if temperature <= 0 or p.ndim != 2 or p.shape[1] != 3:
        raise ValueError("Expected N×3 probabilities and positive temperature")
    z = np.log(p) / float(temperature)
    z -= z.max(axis=1, keepdims=True)
    q = np.exp(z)
    return q / q.sum(axis=1, keepdims=True)


def fit_temperature(probabilities: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """Choose temperature on a held-out chronological calibration slice only."""
    p = np.clip(np.asarray(probabilities, dtype=float), 1e-9, 1.0)
    y = np.asarray(y, dtype=int)
    if len(y) < 100 or p.shape != (len(y), 3):
        raise ValueError("Calibration slice must contain at least 100 labelled rows")
    target = np.asarray([LABELS.index(int(v)) for v in y], dtype=int)
    best_t, best_loss = 1.0, float("inf")
    for t in np.exp(np.linspace(np.log(0.35), np.log(3.0), 121)):
        q = temperature_scale(p, float(t))
        loss = float(log_loss(target, q, labels=[0, 1, 2]))
        if loss < best_loss:
            best_t, best_loss = float(t), loss
    raw_loss = float(log_loss(target, p, labels=[0, 1, 2]))
    return best_t, raw_loss, best_loss


def _models():
    return {
        "logistic": make_pipeline(
            StandardScaler(),
            LogisticRegression(C=0.25, max_iter=600, solver="lbfgs",
                               random_state=27, class_weight="balanced"),
        ),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            learning_rate=0.05, max_iter=120, max_leaf_nodes=15,
            min_samples_leaf=80, l2_regularization=3.0, random_state=27,
        ),
    }


def _folds(n: int, horizon_bars: int, folds: int = 4):
    """Expanding windows: train core -> purge -> calibration -> purge -> test."""
    test_width = int(n * 0.08)
    first_test = int(n * 0.66)
    purge = horizon_bars
    for k in range(folds):
        test_start = first_test + k * test_width
        test_end = min(n, test_start + test_width)
        if test_end - test_start < 100:
            continue
        cal_end = test_start - purge
        cal_start = int(cal_end - max(500, n * 0.08))
        core_end = cal_start - purge
        if cal_start < 100 or core_end < 3000:
            continue
        yield np.arange(0, core_end), np.arange(cal_start, cal_end), np.arange(test_start, test_end)


def evaluate(x, y, meta, horizon_bars: int, confidence_threshold: float = 0.62):
    reports = {}
    for name in [*_models().keys(), "simple_momentum", "no_change_wait"]:
        reports[name] = {"folds": [], "y": [], "pred": [], "proba": [], "meta": []}
    fold_count = 0
    for core_idx, cal_idx, test_idx in _folds(len(y), horizon_bars):
        fold_count += 1
        for name, model in _models().items():
            model.fit(x[core_idx], y[core_idx])
            cal_raw = _aligned_proba(model, x[cal_idx])
            temperature, raw_loss, calibrated_loss = fit_temperature(cal_raw, y[cal_idx])
            test_raw = _aligned_proba(model, x[test_idx])
            test_cal = temperature_scale(test_raw, temperature)
            pred = np.asarray([LABELS[i] for i in np.argmax(test_cal, axis=1)], dtype=int)
            rec = reports[name]
            rec["folds"].append({
                "core_train": int(len(core_idx)), "calibration": int(len(cal_idx)),
                "test": int(len(test_idx)), "temperature": round(temperature, 4),
                "calibration_logloss_raw": round(raw_loss, 5),
                "calibration_logloss_scaled": round(calibrated_loss, 5),
            })
            rec["y"].extend(y[test_idx].tolist())
            rec["pred"].extend(pred.tolist())
            rec["proba"].extend(test_cal.tolist())
            rec["meta"].extend([meta[i] for i in test_idx])
        # Transparent non-ML baselines on the exact same untouched test rows.
        momentum_pred = np.where(x[test_idx, 6] > 0.20, 1,
                                 np.where(x[test_idx, 6] < -0.20, -1, 0)).astype(int)
        momentum_proba = np.full((len(test_idx), 3), 0.10, dtype=float)
        momentum_proba[np.arange(len(test_idx)),
                       [LABELS.index(int(v)) for v in momentum_pred]] = 0.80
        for baseline, pred, proba in (
            ("simple_momentum", momentum_pred, momentum_proba),
            ("no_change_wait", np.zeros(len(test_idx), dtype=int),
             np.tile([0.0, 1.0, 0.0], (len(test_idx), 1))),
        ):
            rec = reports[baseline]
            rec["folds"].append({"test": int(len(test_idx)), "baseline": True})
            rec["y"].extend(y[test_idx].tolist())
            rec["pred"].extend(pred.tolist())
            rec["proba"].extend(proba.tolist())
            rec["meta"].extend([meta[i] for i in test_idx])
    result = {}
    for name, rec in reports.items():
        if not rec["y"]:
            result[name] = {"status": "INSUFFICIENT_WALK_FORWARD_FOLDS"}
            continue
        yy = np.asarray(rec["y"], dtype=int)
        pp = np.asarray(rec["pred"], dtype=int)
        probs = np.asarray(rec["proba"], dtype=float)
        metrics = _metrics(yy, pp, probs, rec["meta"],
                           threshold=confidence_threshold, horizon_bars=horizon_bars)
        metrics["test_log_loss"] = float(log_loss(
            [LABELS.index(int(v)) for v in yy], probs, labels=[0, 1, 2]))
        metrics["mean_confidence"] = float(probs.max(axis=1).mean())
        result[name] = {"status": "EVALUATED", "baseline": name in {"simple_momentum", "no_change_wait"},
                        "folds": rec["folds"], "metrics": metrics}
    return {"fold_count": fold_count, "models": result}


def run_pair(pair: str, bid: str, ask: str, pip: float, data_dir: Path):
    frame = _read_quotes(data_dir / bid, data_dir / ask)
    horizons = {"30m": 2, "4h": 16, "24h": 96}
    out = {"pair": pair, "aligned_bars": len(frame), "horizons": {}}
    for label, bars in horizons.items():
        x, y, meta = build_samples(frame, bars, pip)
        out["horizons"][label] = {
            "samples": int(len(y)),
            "class_distribution": {k: float(np.mean(y == v))
                                   for k, v in (("SELL", -1), ("WAIT", 0), ("BUY", 1))},
            **evaluate(x, y, meta, bars),
        }
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="history")
    parser.add_argument("--output", default="elia_predictive_brain_v2_report.json")
    args = parser.parse_args()
    root = Path(args.data_dir)
    config = {
        "EURUSD": ("eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv", "eurusd-m15-ask-2y.csv"),
        "GBPUSD": ("gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv", "gbpusd-m15-ask-2y.csv"),
    }
    report = {
        "engine": "ELIA_PREDICTIVE_BRAIN_V2", "research_only": True,
        "execution_enabled": False, "probabilities_calibrated_on_separate_chronological_slice": True,
        "calibration": "single scalar temperature selected on calibration slice; test remains untouched",
        "threshold": 0.62, "cost": "executable bid/ask labels + assumed extra 0.10 pip",
        "pairs": {pair: run_pair(pair, bid, ask, 0.0001, root)
                  for pair, (bid, ask) in config.items()},
    }
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
