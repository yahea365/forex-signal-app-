"""Cost-inclusive baseline-vs-overlay TP/SL backtest harness.

Input signals must be generated once by the unchanged entry engine and contain
entry_i, side, baseline_stop, baseline_targets, overlay_stop, overlay_targets.
Matched BID/ASK bars provide executable price-side OHLC. No signal is added or
removed by this harness; missing levels/data are reported as skipped.
"""
from __future__ import annotations
from typing import Any
import math


def _metrics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    values = [float(t["net_pips"]) for t in trades]
    wins = [x for x in values if x > 0]
    losses = [x for x in values if x < 0]
    gross_win, gross_loss = sum(wins), abs(sum(losses))
    equity = peak = max_dd = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    return {
        "trades": len(values),
        "win_rate_pct": round(100 * len(wins) / len(values), 2) if values else None,
        "net_pips": round(sum(values), 2),
        "expectancy_pips": round(sum(values) / len(values), 4) if values else None,
        "profit_factor": round(gross_win / gross_loss, 4) if gross_loss else (None if not values else "INF"),
        "average_win_pips": round(sum(wins) / len(wins), 4) if wins else None,
        "average_loss_pips": round(sum(losses) / len(losses), 4) if losses else None,
        "max_drawdown_pips": round(max_dd, 2),
        "sl_hits": sum(t["exit_reason"] in ("SL", "GAP_SL", "SL_FIRST_AMBIGUOUS") for t in trades),
        "tp_hits": sum(t["exit_reason"] == "TP" for t in trades),
        "expiry_or_data_end": sum(t["exit_reason"] in ("EXPIRY", "DATA_END") for t in trades),
        "ambiguous_same_bar": sum(t["exit_reason"] == "SL_FIRST_AMBIGUOUS" for t in trades),
    }


def simulate(paired_bars: list[dict[str, float]], signals: list[dict[str, Any]], *,
             version: str, pip_size: float, commission_pips: float = 0.0,
             slippage_pips: float = 0.0, swap_pips_per_day: float = 0.0,
             max_holding_bars: int = 96, start_i: int = 0, end_i: int | None = None):
    if pip_size <= 0 or not math.isfinite(pip_size):
        raise ValueError("pip_size must be finite and positive")
    if min(commission_pips, slippage_pips, swap_pips_per_day) < 0:
        raise ValueError("transaction costs must be non-negative")
    end_i = len(paired_bars) if end_i is None else min(end_i, len(paired_bars))
    trades, skipped, next_entry = [], 0, start_i
    for sig in sorted(signals, key=lambda x: int(x.get("entry_i", -1))):
        try:
            entry_i = int(sig["entry_i"])
            side = str(sig["side"]).upper()
            stop = float(sig[f"{version}_stop"])
            targets = [float(x) for x in sig[f"{version}_targets"]]
            if side not in ("BUY", "SELL") or not targets or not start_i <= entry_i < end_i or entry_i < next_entry:
                skipped += 1
                continue
            entrybar = paired_bars[entry_i]
            entry = float(entrybar["a_open"] if side == "BUY" else entrybar["b_open"])
            exit_side = "b" if side == "BUY" else "a"
            stop_hit = target_hit = False
            exit_price, reason, exit_i = None, "EXPIRY", min(end_i - 1, entry_i + max_holding_bars - 1)
            for i in range(entry_i, exit_i + 1):
                bar = paired_bars[i]
                op, hi, lo, cl = (float(bar[f"{exit_side}_{key}"]) for key in ("open","high","low","close"))
                sl_hit = lo <= stop if side == "BUY" else hi >= stop
                tp_hit = any(hi >= target for target in targets) if side == "BUY" else any(lo <= target for target in targets)
                if sl_hit and tp_hit:
                    # OHLC cannot reveal which level was hit first; assume adverse SL.
                    exit_price, reason, exit_i = (min(op, stop) if side == "BUY" else max(op, stop)), "SL_FIRST_AMBIGUOUS", i
                    break
                if sl_hit:
                    exit_price, reason, exit_i = (min(op, stop) if side == "BUY" else max(op, stop)), "GAP_SL" if (op < stop if side == "BUY" else op > stop) else "SL", i
                    break
                if tp_hit:
                    target = min(targets) if side == "BUY" else max(targets)
                    exit_price, reason, exit_i = (max(op, target) if side == "BUY" else min(op, target)), "TP", i
                    break
            if exit_price is None:
                bar = paired_bars[exit_i]
                exit_price = float(bar[f"{exit_side}_close"])
                reason = "DATA_END" if exit_i == end_i - 1 and end_i < len(paired_bars) else "EXPIRY"
            gross = (exit_price - entry if side == "BUY" else entry - exit_price) / pip_size
            days = max(0.0, (float(paired_bars[exit_i]["ts"]) - float(paired_bars[entry_i]["ts"])) / 86_400_000)
            costs = float(commission_pips) + float(slippage_pips) + days * float(swap_pips_per_day)
            trades.append({"side": side, "entry_i": entry_i, "exit_i": exit_i,
                           "gross_pips": gross, "cost_pips": costs,
                           "net_pips": gross - costs, "exit_reason": reason})
            next_entry = exit_i + 1
        except (KeyError, TypeError, ValueError, IndexError, OverflowError):
            skipped += 1
    return {"metrics": _metrics(trades), "trades": trades, "skipped": skipped}


def compare(paired_bars: list[dict[str, float]], signals: list[dict[str, Any]], **costs):
    baseline = simulate(paired_bars, signals, version="baseline", **costs)
    overlay = simulate(paired_bars, signals, version="overlay", **costs)
    return {
        "entry_signal_count": len(signals),
        "baseline": baseline["metrics"],
        "overlay": overlay["metrics"],
        "delta": {
            "net_pips": round((overlay["metrics"]["net_pips"] or 0) - (baseline["metrics"]["net_pips"] or 0), 2),
            "expectancy_pips": (None if baseline["metrics"]["expectancy_pips"] is None or overlay["metrics"]["expectancy_pips"] is None
                                else round(overlay["metrics"]["expectancy_pips"] - baseline["metrics"]["expectancy_pips"], 4)),
            "win_rate_pct": (None if baseline["metrics"]["win_rate_pct"] is None or overlay["metrics"]["win_rate_pct"] is None
                             else round(overlay["metrics"]["win_rate_pct"] - baseline["metrics"]["win_rate_pct"], 2)),
            "max_drawdown_pips": (None if baseline["metrics"]["max_drawdown_pips"] is None or overlay["metrics"]["max_drawdown_pips"] is None
                                  else round(overlay["metrics"]["max_drawdown_pips"] - baseline["metrics"]["max_drawdown_pips"], 2)),
        },
        "baseline_skipped": baseline["skipped"],
        "overlay_skipped": overlay["skipped"],
        "execution_enabled": False,
        "note": "Backtest proxy, not broker fills. Use chronological walk-forward/OOS partitions and matched Bid/Ask candles."
    }
