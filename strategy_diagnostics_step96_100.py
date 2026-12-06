"""Steps 96-100: explain existing OOS strategy failures without tuning.

Offline research only. This module deliberately does not optimize parameters,
select a profitable subset, approve signals, or execute orders.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any
import math

PIP = 0.0001


def utc_session(timestamp_ms: int) -> str:
    hour = datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc).hour
    if 0 <= hour < 7:
        return "ASIA_00_07_UTC"
    if 7 <= hour < 13:
        return "LONDON_07_13_UTC"
    if 13 <= hour < 21:
        return "NEW_YORK_13_21_UTC"
    return "ROLLOVER_21_24_UTC"


def _stats(trades: list[dict[str, Any]]) -> dict[str, Any]:
    vals = [float(t["net"]) for t in trades]
    wins = sum(v for v in vals if v > 0)
    losses = -sum(v for v in vals if v < 0)
    losses_abs = [abs(v) for v in vals if v < 0]
    wins_abs = [v for v in vals if v > 0]
    pf = wins / losses if losses else (math.inf if wins else None)
    avg_win = sum(wins_abs) / len(wins_abs) if wins_abs else None
    avg_loss = sum(losses_abs) / len(losses_abs) if losses_abs else None
    eq = peak = dd = 0.0
    for v in vals:
        eq += v
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return {
        "trades": len(vals),
        "net_pips": round(sum(vals), 4),
        "mean_net_pips": round(sum(vals) / len(vals), 4) if vals else None,
        "win_rate_pct": round(100 * sum(v > 0 for v in vals) / len(vals), 2) if vals else None,
        "average_winner_pips": round(avg_win, 4) if avg_win is not None else None,
        "average_loser_pips": round(avg_loss, 4) if avg_loss is not None else None,
        "average_win_loss_ratio": round(avg_win / avg_loss, 4) if avg_win is not None and avg_loss else None,
        "profit_factor": round(pf, 4) if pf is not None and math.isfinite(pf) else ("INF" if pf == math.inf else None),
        "max_drawdown_pips": round(dd, 4),
    }


def _group(trades: list[dict[str, Any]], key: str) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for trade in trades:
        groups[str(trade[key])].append(trade)
    return {name: _stats(rows) for name, rows in sorted(groups.items())}


def enrich_oos_trades(paired: list[dict[str, Any]], trades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach descriptive time, spread and duration fields to backtest trades."""
    out: list[dict[str, Any]] = []
    for source in trades:
        i, j = int(source["entry_i"]), int(source["exit_i"])
        if i < 0 or j < i or j >= len(paired):
            raise ValueError("trade indices are outside paired quote history")
        entry, exit_ = paired[i], paired[j]
        ts = int(source["entry_ts"])
        if ts != int(entry["ts"]):
            raise ValueError("entry timestamp does not match entry index")
        entry_spread = (entry["a_open"] - entry["b_open"]) / PIP
        exit_spread = (exit_["a_close"] - exit_["b_close"]) / PIP
        out.append({
            **source,
            "month_utc": datetime.fromtimestamp(ts / 1000, tz=timezone.utc).strftime("%Y-%m"),
            "session_utc": utc_session(ts),
            "side": str(source["side"]),
            "exit_reason": str(source["reason"]),
            "holding_bars_m15": j - i + 1,
            "entry_spread_pips": round(entry_spread, 4),
            "exit_spread_pips": round(exit_spread, 4),
        })
    return out


def diagnose_strategy(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Produce descriptive breakdowns; never rank/select groups for live use."""
    if any(not math.isfinite(float(t["net"])) for t in trades):
        raise ValueError("trade net values must be finite")
    if any(float(t["entry_spread_pips"]) < 0 or float(t["exit_spread_pips"]) < 0 for t in trades):
        raise ValueError("negative observed spread is invalid")
    durations = [int(t["holding_bars_m15"]) for t in trades]
    if any(x < 1 for x in durations):
        raise ValueError("holding duration must be >= 1")
    return {
        "overall": _stats(trades),
        "by_side": _group(trades, "side"),
        "by_exit_reason": _group(trades, "exit_reason"),
        "by_month_utc": _group(trades, "month_utc"),
        "by_session_utc": _group(trades, "session_utc"),
        "holding_bars_m15": {
            "min": min(durations) if durations else None,
            "median": sorted(durations)[len(durations)//2] if durations else None,
            "max": max(durations) if durations else None,
        },
        "entry_spread_pips": {
            "median": round(sorted(float(t["entry_spread_pips"]) for t in trades)[len(trades)//2], 4) if trades else None,
            "max": round(max(float(t["entry_spread_pips"]) for t in trades), 4) if trades else None,
        },
        "interpretation_warning": (
            "Descriptive OOS attribution only. Do not select profitable months/sessions/sides; "
            "that would introduce selection bias. No strategy is approved for live signals."
        ),
        "signal_eligible": False,
        "execution_enabled": False,
    }
