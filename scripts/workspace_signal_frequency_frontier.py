#!/usr/bin/env python3
"""Measure the signal-frequency/quality frontier without forcing daily quotas.

Research-only diagnostics. Uses completed-bar signals, next-bar Bid/Ask fills,
existing walk-forward simulator and sensitivity costs. Never changes live engines.
"""
from __future__ import annotations

import hashlib
import json
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import workspace_four_family_lab as lab
import workspace_indicator_sweep as sweep

OUT = ROOT / "research-artifacts" / "signal_frequency_frontier.json"
FAMILY_TIMEFRAMES = {
    "SCALP": ("M15",),
    "SWING": ("H4", "D1"),
    "MULTI_DAY": ("H4", "D1"),
    "FUTURE_TURNING_POINT": ("H1", "H4"),
}
STRATEGIES = {
    "SCALP": ["EMA_CROSS", "BB_MEAN_REVERT", "BB_SQUEEZE_BREAK", "STOCH_TREND",
              "RSI_REVERSAL", "RSI_DIVERGENCE", "DIVERGENCE_CONFLUENCE"],
    "SWING": ["EMA_PULLBACK", "EMA_50_100_STACK", "BASE_150_365", "MACD_TREND",
              "STOCH_TREND", "ADX_DI_TREND", "FIB_PULLBACK", "PRICE_BREAKOUT",
              "ICHIMOKU_TREND", "DIVERGENCE_CONFLUENCE"],
    "MULTI_DAY": ["EMA_50_100_STACK", "BASE_150_365", "MACD_TREND", "ADX_DI_TREND",
                  "EMA_PULLBACK", "PRICE_BREAKOUT", "FIB_PULLBACK", "ICHIMOKU_TREND"],
    "FUTURE_TURNING_POINT": ["BB_MEAN_REVERT", "RSI_REVERSAL", "FIB_PULLBACK",
                             "STOCH_TREND", "RSI_DIVERGENCE", "DIVERGENCE_CONFLUENCE"],
}
PARAMS = [
    {"fast": 9, "slow": 21, "trend": 200, "rsi_low": 30, "rsi_high": 70,
     "lookback": 20, "fib": .618, "hold": 4, "sl": 1.2, "rr": 1.5},
    {"fast": 5, "slow": 20, "trend": 200, "rsi_low": 25, "rsi_high": 75,
     "lookback": 30, "fib": .5, "hold": 8, "sl": 1.5, "rr": 1.8},
    {"fast": 12, "slow": 26, "trend": 150, "rsi_low": 35, "rsi_high": 65,
     "lookback": 50, "fib": .382, "hold": 16, "sl": 1.8, "rr": 2.0},
]
TARGETS = {
    "SCALP": (15, 20),
    "SWING": (3, 5),
    "MULTI_DAY": (1, 2),
    "FUTURE_TURNING_POINT": (0, 0),  # event-driven; no quota
}


def daily_signal_counts(pairs, signals):
    """Count confirmed signal bars by UTC date; no synthetic calendar days."""
    # Include every observed market-data day, including days with zero signals;
    # counting active days only would inflate the reported daily frequency.
    counts = Counter()
    for pair in pairs:
        day = datetime.fromtimestamp(pair[0]["ts"] / 1000, tz=timezone.utc).date().isoformat()
        counts.setdefault(day, 0)
    previous_side = 0
    for i, side in enumerate(signals):
        # Trend-state strategies can repeat BUY/SELL on every bar. Count only
        # a new setup transition, not every candle spent in the same state.
        if side and side != previous_side:
            day = datetime.fromtimestamp(pairs[i][0]["ts"] / 1000, tz=timezone.utc).date().isoformat()
            counts[day] += 1
        previous_side = side
    return dict(sorted(counts.items()))


def summarize_frequency(counts, family):
    values = list(counts.values())
    if not values:
        return {"observed_days": 0, "mean_signals_per_active_day": 0.0,
                "median_signals_per_active_day": 0.0, "target_day_share": 0.0 if TARGETS[family][1] else None,
                "target_range": list(TARGETS[family])}
    low, high = TARGETS[family]
    target_share = (sum(low <= x <= high for x in values) / len(values)) if high else None
    return {
        "observed_days": len(values),
        "mean_signals_per_active_day": statistics.mean(values),
        "median_signals_per_active_day": statistics.median(values),
        "p90_signals_per_active_day": sorted(values)[min(len(values)-1, int(.9 * (len(values)-1)))],
        "target_day_share": target_share,
        "target_range": [low, high],
        "daily_counts": counts,
    }


def run():
    report = {
        "schema_version": "1.0", "research_only": True, "execution_enabled": False,
        "purpose": "Quantify the frequency-versus-quality frontier; target ranges are diagnostics, never forced quotas.",
        "target_daily_signals_per_symbol": {k: list(v) for k, v in TARGETS.items()},
        "methodology": [
            "Only completed bars can generate a signal; entry is on the next bar using Bid/Ask sides.",
            "Raw signal frequency is counted by UTC date; tradable/executed trades are reported separately.",
            "Overlapping positions are handled by the shared simulator and are not counted as independent entries.",
            "Three chronological test folds; three sensitivity cost cases; same-bar ambiguity uses stop-first.",
            "All strategies/configurations remain exploratory; no holdout, statistical approval, or production promotion.",
        ],
        "results": [], "data_audit": [], "limitations": [
            "Input repository history is M15 for EURUSD/GBPUSD; SCALP frequency is not a native M1/M5 scalp validation.",
            "H1/H4/D1 are resampled from M15, not native independent timeframe feeds.",
            "Raw provider provenance, unexplained weekday flat bars, USDJPY long history, DXY/news alignment and broker costs remain limitations.",
            "Daily UTC buckets are used for reproducibility; session-local/day-boundary analysis is still needed.",
            "High frequency alone is not quality. A configuration with target frequency but negative expectancy is a failure, not a candidate.",
        ],
    }
    for symbol, (bid_file, ask_file, pip) in lab.PAIRS.items():
        bid = lab.read_csv(lab.HISTORY / bid_file)
        ask = lab.read_csv(lab.HISTORY / ask_file)
        audit = lab.audit_pair(symbol, bid, ask)
        pairs = lab.align(bid, ask)
        audit["aligned_rows_used"] = len(pairs)
        report["data_audit"].append(audit)
        if not audit["valid"] or len(pairs) < 5000:
            report["limitations"].append(f"{symbol}: integrity/coverage threshold failed; no frontier scored.")
            continue

        for family, strategies in STRATEGIES.items():
            for timeframe in FAMILY_TIMEFRAMES[family]:
                data = lab.resample(pairs, timeframe)
                if len(data) < 1000:
                    report["limitations"].append(f"{symbol}/{family}/{timeframe}: insufficient resampled history.")
                    continue
                n = len(data)
                warm = int(n * .20)
                fold_size = max(1, int(n * .20))
                for strategy in strategies:
                    for param_index, params in enumerate(PARAMS, start=1):
                        signal, atr_values = sweep.signals(data, family, strategy, params)
                        freq = summarize_frequency(daily_signal_counts(data, signal), family)
                        for cost in lab.COST_CASES:
                            folds = []
                            for fold_index in range(3):
                                start = warm + fold_index * fold_size
                                end = min(n, warm + (fold_index + 1) * fold_size)
                                trades = lab.simulate(
                                    data, signal, atr_values, pip, cost,
                                    params["hold"], params["sl"], params["rr"],
                                    start, end, 3.0,
                                )
                                folds.append(lab.metrics(trades))
                            valid_exp = [x["expectancy_pips"] for x in folds
                                         if x["expectancy_pips"] is not None]
                            report["results"].append({
                                "symbol": symbol, "family": family, "timeframe": timeframe,
                                "strategy": strategy, "param_id": f"P{param_index}",
                                "params": params, "cost_case": cost["name"],
                                "frequency": freq,
                                "walk_forward": {
                                    "folds": folds,
                                    "trades": sum(x["trades"] for x in folds),
                                    "mean_fold_expectancy_pips": statistics.mean(valid_exp) if valid_exp else None,
                                    "all_observed_folds_positive": len(folds) == 3 and
                                        all(x["expectancy_pips"] is not None and
                                            x["expectancy_pips"] > 0 and x["trades"] >= 5
                                            for x in folds),
                                },
                                "decision": "DIAGNOSTIC_ONLY_NOT_APPROVED",
                            })
    report["summary"] = {
        "result_rows": len(report["results"]),
        "family_counts": {family: sum(x["family"] == family for x in report["results"])
                          for family in STRATEGIES},
        "positive_expectancy_all_folds_rows": sum(
            x["walk_forward"]["all_observed_folds_positive"] for x in report["results"]),
        "target_frequency_rows": sum(
            x["frequency"]["target_day_share"] is not None and
            x["frequency"]["target_day_share"] >= .50 for x in report["results"]),
        "no_holdout_used": True,
        "promotion_allowed": False,
    }
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    report["sha256"] = hashlib.sha256(payload.encode()).hexdigest()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"summary": report["summary"], "file": str(OUT),
                      "sha256": report["sha256"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run()
