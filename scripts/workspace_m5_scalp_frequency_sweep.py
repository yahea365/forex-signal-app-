#!/usr/bin/env python3
"""Exploratory M5 scalp sweep on audited multiweek Dukascopy Bid/Ask data.

No synthetic candles, no order routing, no production promotion. The script
reuses the existing research simulator and records daily candidate frequency
separately from simulated trade count.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import workspace_four_family_lab as lab  # noqa: E402

SYMBOLS = {"eurusd": ("EURUSD", 0.0001), "gbpusd": ("GBPUSD", 0.0001),
           "usdjpy": ("USDJPY", 0.01)}
PROBE_FROM = os.getenv("PROBE_DATE", "2026-10-01")
PROBE_TO = os.getenv("PROBE_TO", "2026-12-01")


def daily_signal_frequency(pairs, signals):
    counts = Counter()
    for (bid, _ask), signal in zip(pairs, signals):
        if not signal:
            continue
        day = datetime.fromtimestamp(bid["ts"] / 1000, tz=timezone.utc).date().isoformat()
        counts[day] += 1
    values = list(counts.values())
    # Include observed market days with no signal; count days from the data itself.
    all_days = sorted({datetime.fromtimestamp(pair[0]["ts"] / 1000, tz=timezone.utc).date().isoformat()
                       for pair in pairs})
    full = [counts.get(day, 0) for day in all_days]
    return {
        "observed_utc_days": len(all_days),
        "candidate_bars": sum(full),
        "mean_candidates_per_observed_day": statistics.mean(full) if full else None,
        "median_candidates_per_observed_day": statistics.median(full) if full else None,
        "days_with_15_to_20_candidates": sum(15 <= value <= 20 for value in full),
        "share_days_in_15_to_20_range": (sum(15 <= value <= 20 for value in full) / len(full)) if full else None,
        "daily_candidate_counts": {day: counts.get(day, 0) for day in all_days},
    }


def load_m5_pairs(data_dir: Path, symbol_key: str):
    symbol, pip = SYMBOLS[symbol_key]
    stem = f"{symbol_key}-m5"
    bid_path = data_dir / f"{stem}-bid-{PROBE_FROM}-{PROBE_TO}.csv"
    ask_path = data_dir / f"{stem}-ask-{lab.PROBE_DATE.isoformat()}-{lab.NEXT_DATE.isoformat()}.csv"
    if not bid_path.exists() or not ask_path.exists():
        return symbol, pip, []
    bid, ask = lab.read_csv(bid_path), lab.read_csv(ask_path)
    return symbol, pip, lab.align(bid, ask)


def run_sweep(data_dir: Path):
    report = {
        "schema_version": "1.0",
        "research_only": True,
        "execution_enabled": False,
        "source": "Dukascopy M1 Bid/Ask, complete contiguous M5 aggregation",
        "scope": "SCALP exploratory only; not a four-family approval",
        "symbols": {},
        "limitations": [
            "The requested two-month sample is a research probe, not a multi-year validation.",
            "UTC calendar days are used for descriptive frequency; this is not broker session normalization.",
            "Daily candidate count is not executable trade count.",
            "Commission, slippage and swap cases are sensitivity assumptions, not measured broker costs.",
            "No candidate is promoted by this script."
        ]
    }
    for key in SYMBOLS:
        symbol, pip, pairs = load_m5_pairs(data_dir, key)
        if len(pairs) < 500:
            report["symbols"][symbol] = {"status": "INSUFFICIENT_M5_HISTORY", "matched_bars": len(pairs)}
            continue
        configs = [
            {"fast": 8, "slow": 21, "rsi_low": 30, "rsi_high": 70, "lookback": 16, "fib": .382},
            {"fast": 12, "slow": 26, "rsi_low": 32, "rsi_high": 68, "lookback": 20, "fib": .5},
            {"fast": 20, "slow": 50, "rsi_low": 35, "rsi_high": 65, "lookback": 30, "fib": .618},
        ]
        configs_out = []
        rows = lab.experiment(symbol, pairs, pip, "M5", "SCALP")
        for index, cfg in enumerate(configs, 1):
            signals, atrs = lab.signal_series("SCALP", pairs, **cfg)
            frequency = daily_signal_frequency(pairs, signals)
            selected = [row for row in rows if row["config_id"] == f"C{index}"]
            configs_out.append({
                "config_id": f"C{index}",
                "parameters": cfg,
                "frequency": frequency,
                "cost_and_spread_scenarios": selected,
                "promotion": "NOT_APPROVED_RESEARCH_ONLY",
            })
        report["symbols"][symbol] = {
            "status": "EXPLORATORY_SWEEP_COMPLETED",
            "matched_m5_bid_ask_bars": len(pairs),
            "coverage_start_ms": pairs[0][0]["ts"],
            "coverage_end_ms": pairs[-1][0]["ts"],
            "configurations": configs_out,
        }
    return report


def main():
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dukascopy-probe"
    report = run_sweep(data_dir)
    output = data_dir / "m5_scalp_frequency_sweep.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": str(output),
        "symbols": {symbol: {"status": item["status"],
            "matched_m5_bid_ask_bars": item.get("matched_m5_bid_ask_bars", 0)}
            for symbol, item in report["symbols"].items()}
    }, indent=2))
    if any(item["status"] == "INSUFFICIENT_M5_HISTORY" for item in report["symbols"].values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
