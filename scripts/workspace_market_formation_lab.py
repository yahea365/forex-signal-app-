#!/usr/bin/env python3
"""Exploratory market-formation and wave-state event study on verified paired FX data.

Uses synchronized bid/ask M1 CSV files from the workflow probe. It creates midpoint
bars only where both sides exist, never forward-fills missing data, and emits no
trade signals. All predictive and economic conclusions remain research-only.
"""
from __future__ import annotations

import csv
import json
import math
import os
import statistics
from pathlib import Path

from workspace_agent.market_formation import bar_features, forward_outcome, research_hypotheses

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.getenv("WORKSPACE_DUKASCOPY_DATA", ROOT / "dukascopy-probe"))
OUT = Path(os.getenv("WORKSPACE_RESEARCH_ARTIFACTS", ROOT / "research-artifacts"))
FROM = os.getenv("PROBE_DATE", "2026-10-01")
TO = os.getenv("PROBE_TO", "2026-12-01")
PIPS = {"eurusd": 0.0001, "gbpusd": 0.0001, "usdjpy": 0.01}
FAMILY_CONFIG = {
    "SCALP": ("M5", 5, 6),
    "SWING": ("M15", 15, 16),
    "MULTI_DAY": ("H4", 240, 6),
    "FUTURE_TURNING_POINT": ("M15", 15, 24),
}


def load_side(symbol: str, side: str) -> list[dict]:
    path = DATA / f"{symbol}-m1-{side}-{FROM}-{TO}.csv"
    if not path.exists():
        raise FileNotFoundError(f"Missing verified raw source: {path}")
    rows = []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for raw in csv.DictReader(handle):
            try:
                row = {"timestamp": int(raw["timestamp"])}
                row.update({key: float(raw[key]) for key in ("open", "high", "low", "close")})
                if not all(math.isfinite(row[k]) and row[k] > 0 for k in ("open", "high", "low", "close")):
                    continue
                rows.append(row)
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
    rows.sort(key=lambda x: x["timestamp"])
    return rows


def synchronized_mid(bid_rows: list[dict], ask_rows: list[dict], pip: float) -> list[dict]:
    bid = {x["timestamp"]: x for x in bid_rows}
    ask = {x["timestamp"]: x for x in ask_rows}
    result = []
    for stamp in sorted(set(bid) & set(ask)):
        b, a = bid[stamp], ask[stamp]
        if any(a[k] < b[k] for k in ("open", "close")):
            continue
        result.append({
            "timestamp": stamp,
            "open": (b["open"] + a["open"]) / 2,
            "high": (b["high"] + a["high"]) / 2,
            "low": (b["low"] + a["low"]) / 2,
            "close": (b["close"] + a["close"]) / 2,
            "spread_pips": (a["close"] - b["close"]) / pip,
        })
    return result


def aggregate_complete(rows: list[dict], minutes: int, pip: float) -> list[dict]:
    bucket_ms = minutes * 60_000
    buckets: dict[int, list[dict]] = {}
    for row in rows:
        start = (row["timestamp"] // bucket_ms) * bucket_ms
        buckets.setdefault(start, []).append(row)
    result = []
    for start, items in sorted(buckets.items()):
        items.sort(key=lambda x: x["timestamp"])
        if len(items) != minutes:
            continue
        if any(items[i]["timestamp"] - items[i - 1]["timestamp"] != 60_000 for i in range(1, minutes)):
            continue
        result.append({
            "timestamp": start,
            "open": items[0]["open"],
            "high": max(x["high"] for x in items),
            "low": min(x["low"] for x in items),
            "close": items[-1]["close"],
            "spread_pips": statistics.mean(x["spread_pips"] for x in items),
        })
    return result


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(fraction * len(ordered)) - 1))]


def analyze_family(symbol: str, bars: list[dict], family: str, timeframe: str, horizon: int) -> dict:
    pip = PIPS[symbol]
    samples = []
    step = max(1, len(bars) // 300)
    for index in range(40, len(bars) - horizon, step):
        features = bar_features(bars, index, lookback=20)
        outcome = forward_outcome(bars, index, horizon)
        if features.get("status") != "AVAILABLE" or outcome.get("status") != "AVAILABLE":
            continue
        pressure = features["directional_pressure"]
        forward = outcome["forward_return"]
        if pressure == 0 or forward == 0:
            continue
        samples.append({
            "pressure": pressure,
            "forward": forward,
            "direction_hit": int((pressure > 0) == (forward > 0)),
            "reversal": int((pressure > 0) != (forward > 0) and abs(forward) >= pip),
            "exhaustion": features["wave_exhaustion_proxy"],
            "efficiency": features["path_efficiency"],
            "acceleration": features["normalized_acceleration"],
            "cluster": features["event_cluster_intensity_proxy"],
            "expansion": features["range_expansion_ratio"],
            "spread_pips": bars[index].get("spread_pips"),
            "forward_pips": forward / pip,
        })
    if not samples:
        return {"symbol": symbol.upper(), "family": family, "timeframe": timeframe,
                "horizon_bars": horizon, "samples": 0, "status": "INSUFFICIENT_SAMPLE"}
    all_reversal = statistics.mean(x["reversal"] for x in samples)
    threshold = percentile([x["exhaustion"] for x in samples], .75)
    high_exhaustion = [x for x in samples if x["exhaustion"] >= threshold]
    directional_gross = statistics.mean((1 if x["pressure"] > 0 else -1) * x["forward_pips"] for x in samples)
    avg_spread = statistics.mean(x["spread_pips"] for x in samples if x["spread_pips"] is not None)
    # Sensitivity only: round-trip spread plus 0.2 pip assumed slippage; commission/swap excluded.
    estimated_net = directional_gross - 2 * avg_spread - 0.2
    return {
        "symbol": symbol.upper(), "family": family, "timeframe": timeframe, "horizon_bars": horizon,
        "samples": len(samples), "sample_step_bars": step, "status": "EVENT_STUDY_ONLY",
        "pressure_direction_hit_rate": statistics.mean(x["direction_hit"] for x in samples),
        "unconditional_reversal_rate": all_reversal,
        "top_quartile_exhaustion_reversal_rate": statistics.mean(x["reversal"] for x in high_exhaustion) if high_exhaustion else None,
        "top_quartile_exhaustion_count": len(high_exhaustion),
        "mean_path_efficiency": statistics.mean(x["efficiency"] for x in samples),
        "mean_event_cluster_proxy": statistics.mean(x["cluster"] for x in samples),
        "mean_directional_gross_pips_per_label": directional_gross,
        "mean_spread_pips": avg_spread,
        "estimated_net_pips_after_spread_and_assumed_slippage": estimated_net,
        "cost_limitations": ["spread from this sampled feed", "0.2 pip round-trip slippage sensitivity assumption",
                             "commission and swap not included", "not broker-fill simulation"],
        "no_strategy_approved": True,
        "holdout_used": False,
        "causal_mechanism_identified": False,
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": "1.0", "created_for": "2026-12-19", "source": "Dukascopy Node public M1 bid/ask probe",
        "requested_from": FROM, "requested_to_exclusive": TO, "research_only": True, "execution_enabled": False,
        "holdout_used": False, "global_fx_order_flow_available": False, "dxy_feed_available": False,
        "method": "synchronized midpoint closed bars; event-study labels; chronological source; no signal activation",
        "hypotheses": research_hypotheses(), "results": [], "data_coverage": {},
        "limitations": ["Dukascopy sampled feed is not user's broker feed or consolidated OTC FX flow",
            "price event-cluster score is not a fitted Hawkes process",
            "candle anatomy and wave features are proxies, not identified causes",
            "short sample and sparse long-horizon labels limit inference",
            "no untouched holdout, broker commissions, swaps or verified slippage",
            "positive exploratory statistics would not imply operational approval"],
    }
    for symbol in PIPS:
        bid = load_side(symbol, "bid")
        ask = load_side(symbol, "ask")
        mid = synchronized_mid(bid, ask, PIPS[symbol])
        report["data_coverage"][symbol.upper()] = {
            "bid_rows": len(bid), "ask_rows": len(ask), "matched_mid_rows": len(mid),
            "source_hashes": {"bid": __import__("hashlib").sha256((DATA / f"{symbol}-m1-bid-{FROM}-{TO}.csv").read_bytes()).hexdigest(),
                              "ask": __import__("hashlib").sha256((DATA / f"{symbol}-m1-ask-{FROM}-{TO}.csv").read_bytes()).hexdigest()},
        }
        for family, (timeframe, minutes, horizon) in FAMILY_CONFIG.items():
            bars = aggregate_complete(mid, minutes, PIPS[symbol])
            report["results"].append(analyze_family(symbol, bars, family, timeframe, horizon))
    out = OUT / "market_formation_wave_intelligence_report.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(out), "result_groups": len(report["results"]),
                      "sample_counts": {f"{x['symbol']}:{x['family']}": x["samples"] for x in report["results"]},
                      "statuses": {x["status"] for x in report["results"]},
                      "research_only": True, "execution_enabled": False}, indent=2))
    if any(x["status"] == "INSUFFICIENT_SAMPLE" for x in report["results"]):
        raise SystemExit(0)


if __name__ == "__main__":
    main()
