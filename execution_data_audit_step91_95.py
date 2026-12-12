"""Steps 91-95: strict historical BID/ASK and execution-cost research audit.

Offline research only. No network access, live signal approval, or order execution.
"""
from __future__ import annotations

import csv
import math
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any

PIP = 0.0001
M15_MS = 15 * 60 * 1000


def _read_ohlc(path: str | Path) -> tuple[dict[int, dict[str, float]], dict[str, int]]:
    rows: dict[int, dict[str, float]] = {}
    diag = {"rows_seen": 0, "invalid_rows": 0, "duplicate_timestamps": 0,
            "out_of_order_rows": 0, "invalid_ohlc": 0}
    previous_ts: int | None = None
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"timestamp", "open", "high", "low", "close"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise ValueError(f"CSV must contain {sorted(required)}: {path}")
        for raw in reader:
            diag["rows_seen"] += 1
            try:
                ts_float = float(raw["timestamp"])
                if not math.isfinite(ts_float) or not ts_float.is_integer():
                    raise ValueError("timestamp must be an integer millisecond value")
                ts = int(ts_float)
                values = {k: float(raw[k]) for k in ("open", "high", "low", "close")}
                if not all(math.isfinite(v) and v > 0 for v in values.values()):
                    raise ValueError("OHLC must be finite and positive")
                if values["high"] < max(values["open"], values["close"], values["low"]):
                    diag["invalid_ohlc"] += 1
                    raise ValueError("high below OHLC component")
                if values["low"] > min(values["open"], values["close"], values["high"]):
                    diag["invalid_ohlc"] += 1
                    raise ValueError("low above OHLC component")
                if ts in rows:
                    diag["duplicate_timestamps"] += 1
                    raise ValueError("duplicate timestamp")
                if previous_ts is not None and ts < previous_ts:
                    diag["out_of_order_rows"] += 1
                previous_ts = ts
                rows[ts] = values
            except (TypeError, ValueError, OverflowError, KeyError):
                diag["invalid_rows"] += 1
    return rows, diag


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def audit_bid_ask_pair(bid_path: str | Path, ask_path: str | Path, pip_size: float = PIP) -> dict[str, Any]:
    """Strictly audit two OHLC files and calculate observed open-spread distribution."""
    if isinstance(pip_size, bool) or not isinstance(pip_size, (int, float)) or not math.isfinite(float(pip_size)) or pip_size <= 0:
        raise ValueError("pip_size must be finite and positive")
    pip_size = float(pip_size)
    bid, bd = _read_ohlc(bid_path)
    ask, ad = _read_ohlc(ask_path)
    bid_ts, ask_ts = set(bid), set(ask)
    common = sorted(bid_ts & ask_ts)
    spreads: list[float] = []
    crossed = 0
    for ts in common:
        b, a = bid[ts], ask[ts]
        if any(a[k] < b[k] for k in ("open", "high", "low", "close")):
            crossed += 1
            continue
        spreads.append((a["open"] - b["open"]) / pip_size)
    missing_bid = len(ask_ts - bid_ts)
    missing_ask = len(bid_ts - ask_ts)
    gaps = [common[i] - common[i - 1] for i in range(1, len(common))]
    gap_counts = Counter()
    for gap in gaps:
        if gap > M15_MS:
            gap_counts["over_15m"] += 1
            if gap >= 60 * 60 * 1000:
                gap_counts["at_least_60m"] += 1
            if gap < 36 * 60 * 60 * 1000:
                gap_counts["under_36h"] += 1
    status = "PASS_DATA_INTEGRITY" if not (
        bd["invalid_rows"] or ad["invalid_rows"] or missing_bid or missing_ask or crossed
    ) else "REJECT_DATA_INTEGRITY"
    return {
        "status": status,
        "pip_size": pip_size,
        "bid_rows_seen": bd["rows_seen"], "ask_rows_seen": ad["rows_seen"],
        "bid_invalid_rows": bd["invalid_rows"], "ask_invalid_rows": ad["invalid_rows"],
        "bid_duplicate_timestamps": bd["duplicate_timestamps"],
        "ask_duplicate_timestamps": ad["duplicate_timestamps"],
        "bid_out_of_order_rows": bd["out_of_order_rows"],
        "ask_out_of_order_rows": ad["out_of_order_rows"],
        "matched_timestamps": len(common), "missing_bid_timestamps": missing_bid,
        "missing_ask_timestamps": missing_ask, "crossed_ohlc_rows": crossed,
        "gap_counts": dict(gap_counts),
        "spread_open_pips": {
            "p50": _percentile(spreads, .50), "p90": _percentile(spreads, .90),
            "p95": _percentile(spreads, .95), "p99": _percentile(spreads, .99),
            "max": max(spreads) if spreads else None,
            "over_2_pips_pct": 100 * sum(x > 2 for x in spreads) / len(spreads) if spreads else None,
            "over_5_pips_pct": 100 * sum(x > 5 for x in spreads) / len(spreads) if spreads else None,
            "over_10_pips_pct": 100 * sum(x > 10 for x in spreads) / len(spreads) if spreads else None,
            "sample_count": len(spreads),
        },
        "source_files": {"bid": Path(bid_path).name, "ask": Path(ask_path).name},
        "warning": "Historical M15 OHLC spread is not a substitute for live broker tick spread, commission, slippage or swap.",
    }


def chronological_trade_folds(trades: list[dict[str, Any]], folds: int = 6) -> list[list[float]]:
    """Assign chronologically ordered trades to contiguous, near-equal-count folds."""
    if isinstance(folds, bool) or not isinstance(folds, int) or folds < 2:
        raise ValueError("folds must be an integer >= 2")
    ordered = sorted(trades, key=lambda x: (int(x["entry_ts"]), int(x["exit_ts"])))
    if not ordered:
        return [[] for _ in range(folds)]
    result: list[list[float]] = []
    for i in range(folds):
        lo = i * len(ordered) // folds
        hi = (i + 1) * len(ordered) // folds
        result.append([float(x["net"]) for x in ordered[lo:hi]])
    return result


def summarize_execution_trades(trades: list[dict[str, Any]]) -> dict[str, Any]:
    values = [float(t["net"]) for t in trades]
    wins = sum(v for v in values if v > 0)
    losses = -sum(v for v in values if v < 0)
    curve = peak = max_dd = 0.0
    for value in values:
        curve += value
        peak = max(peak, curve)
        max_dd = max(max_dd, peak - curve)
    pf = wins / losses if losses else (math.inf if wins else None)
    return {"trades": len(values), "net_pips": round(sum(values), 4),
            "mean_pips": round(sum(values) / len(values), 6) if values else None,
            "win_rate_pct": round(100 * sum(v > 0 for v in values) / len(values), 2) if values else None,
            "profit_factor": round(pf, 4) if pf is not None and math.isfinite(pf) else pf,
            "max_drawdown_pips": round(max_dd, 4)}
