"""Direct, causal replay of the PR149 EURUSD/GBPUSD research overlay.

This is a fixed-parameter temporal evaluation, not parameter optimization. It uses
M15 BID/ASK files, derives completed H1 bars from BID M15, fills at the next bar
open, and exits on the executable opposite side. Broker commission/slippage/swap
are intentionally UNAVAILABLE until verified inputs are supplied.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from types import SimpleNamespace
from typing import Iterable
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.quant_lab.eu_gu_research_overlay import analyze_eu_gu_overlay

M15_MS = 15 * 60_000
H1_MS = 60 * 60_000
MAX_HOLD_MS = 5 * 24 * 60 * 60_000
WARMUP_BARS = 24 * 4
FOLDS = 6


@dataclass(frozen=True)
class Bar:
    time: int
    open: float
    high: float
    low: float
    close: float


def load_csv(path: Path) -> dict[int, Bar]:
    out: dict[int, Bar] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        required = {"timestamp", "open", "high", "low", "close"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"{path}: required columns are {sorted(required)}")
        for line, row in enumerate(reader, 2):
            try:
                ts = int(row["timestamp"])
                values = [float(row[k]) for k in ("open", "high", "low", "close")]
            except (TypeError, ValueError, KeyError) as exc:
                raise ValueError(f"{path}:{line}: invalid numeric row") from exc
            op, hi, lo, cl = values
            if ts <= 0 or not all(math.isfinite(x) and x > 0 for x in values):
                raise ValueError(f"{path}:{line}: non-finite/non-positive OHLC")
            if not (lo <= min(op, cl) <= max(op, cl) <= hi):
                raise ValueError(f"{path}:{line}: invalid OHLC ordering")
            if ts in out:
                raise ValueError(f"{path}:{line}: duplicate timestamp {ts}")
            out[ts] = Bar(ts, op, hi, lo, cl)
    return out


def remove_stale_flat_runs(rows: list[Bar], minimum_run: int = 8) -> tuple[list[Bar], int]:
    """Remove long repeated identical OHLC runs rather than treating stale carry-forward as price action."""
    keep: list[Bar] = []
    removed = 0
    i = 0
    while i < len(rows):
        j = i + 1
        key = (rows[i].open, rows[i].high, rows[i].low, rows[i].close)
        while j < len(rows) and (rows[j].open, rows[j].high, rows[j].low, rows[j].close) == key:
            j += 1
        if j - i >= minimum_run:
            removed += j - i
        else:
            keep.extend(rows[i:j])
        i = j
    return keep, removed


def join_bid_ask(bid: dict[int, Bar], ask: dict[int, Bar]) -> tuple[list[Bar], list[Bar], dict]:
    common = sorted(set(bid) & set(ask))
    bid_rows, ask_rows = [], []
    invalid_spread = 0
    for ts in common:
        b, a = bid[ts], ask[ts]
        if a.close <= b.close or a.open <= b.open:
            invalid_spread += 1
            continue
        bid_rows.append(b)
        ask_rows.append(a)
    bid_rows, flat_bid = remove_stale_flat_runs(bid_rows)
    ask_by_ts = {x.time: x for x in ask_rows}
    bid_ts = {x.time for x in bid_rows}
    ask_rows = [ask_by_ts[x.time] for x in bid_rows if x.time in ask_by_ts]
    return bid_rows, ask_rows, {
        "bid_rows": len(bid), "ask_rows": len(ask), "matched_timestamps": len(common),
        "invalid_spread_rows": invalid_spread, "stale_flat_bid_rows_removed": flat_bid,
        "usable_rows": len(bid_rows), "unmatched_bid_ask_rows": len(set(bid) ^ set(ask)),
    }


def completed_h1(rows: list[Bar]) -> list[Bar]:
    buckets: dict[int, list[Bar]] = defaultdict(list)
    for row in rows:
        buckets[row.time // H1_MS].append(row)
    result = []
    for bucket, group in sorted(buckets.items()):
        group.sort(key=lambda x: x.time)
        if len(group) != 4:
            continue
        expected = [bucket * H1_MS + n * M15_MS for n in range(4)]
        if [x.time for x in group] != expected:
            continue
        result.append(Bar(bucket * H1_MS, group[0].open,
                          max(x.high for x in group), min(x.low for x in group),
                          group[-1].close))
    return result


def _price(row: Bar, side: str) -> float:
    return row.open if side == "open" else row.high if side == "high" else row.low if side == "low" else row.close


def evaluate_trade(signal: dict, bid_future: list[Bar], ask_future: list[Bar], pip: float) -> dict | None:
    if not bid_future or len(bid_future) != len(ask_future):
        return None
    direction = signal["direction"]
    is_buy = direction == "BUY"
    entry_row_bid, entry_row_ask = bid_future[0], ask_future[0]
    entry = entry_row_ask.open if is_buy else entry_row_bid.open
    ref_entry = float(signal["entry"])
    stop_dist = abs(ref_entry - float(signal["stop_loss"]))
    target_dist = abs(float(signal["take_profits"][0]) - ref_entry)
    stop = entry - stop_dist if is_buy else entry + stop_dist
    target = entry + target_dist if is_buy else entry - target_dist
    expires = int(signal.get("expires_minutes") or 240) * 60_000
    start_ts = bid_future[0].time
    end_ts = start_ts + expires
    last_exit = None
    outcome = "TIME_EXIT"
    exit_price = None
    exit_ts = None
    previous_ts = None
    for b, a in zip(bid_future, ask_future):
        if b.time > end_ts:
            break
        # A missing M15 bar makes intragap stop/target ordering unknowable.
        # Exit at the first available executable open; never bridge the gap.
        if previous_ts is not None and b.time - previous_ts != M15_MS:
            gap_open = b.open if is_buy else a.open
            if (is_buy and gap_open <= stop) or (not is_buy and gap_open >= stop):
                outcome = "GAP_STOP"
            elif (is_buy and gap_open >= target) or (not is_buy and gap_open <= target):
                outcome = "GAP_TARGET"
            else:
                outcome = "DATA_GAP_EXIT"
            exit_price, exit_ts = gap_open, b.time
            break
        previous_ts = b.time
        # BUY exits sell into BID; SELL exits buy back at ASK.
        adverse = (b.low <= stop) if is_buy else (a.high >= stop)
        favorable = (b.high >= target) if is_buy else (a.low <= target)
        if adverse and favorable:
            outcome, exit_price, exit_ts = "STOP_AMBIGUOUS_BAR_CONSERVATIVE", stop, b.time
            break
        if adverse:
            outcome, exit_price, exit_ts = "STOP", stop, b.time
            break
        if favorable:
            outcome, exit_price, exit_ts = "TP1", target, b.time
            break
        last_exit = (b, a)
    if exit_price is None:
        # The available history must cover the entire declared holding horizon.
        # Otherwise this trade is right-censored, not a TIME_EXIT at the data/fold edge.
        if last_exit is None or last_exit[0].time < end_ts:
            return None
        b, a = last_exit
        exit_price = b.close if is_buy else a.close
        exit_ts = b.time
    gross_pips = (exit_price - entry) / pip * (1 if is_buy else -1)
    return {
        "motor": signal["engine"], "cycle": signal["cycle"], "direction": direction,
        "signal_ts_ms": int(signal["_signal_ts_ms"]), "entry_ts_ms": start_ts,
        "exit_ts_ms": exit_ts, "entry": round(entry, 6), "exit": round(exit_price, 6),
        "gross_pips": round(gross_pips, 3), "outcome": outcome,
        "net_pips": None, "net_status": "UNAVAILABLE_BROKER_COMMISSION_SLIPPAGE_SWAP",
    }


def summarize(trades: list[dict]) -> dict:
    if not trades:
        return {"trades": 0, "sample_status": "INSUFFICIENT_SAMPLE"}
    values = [float(x["gross_pips"]) for x in trades]
    wins = [x for x in values if x > 0]
    losses = [x for x in values if x < 0]
    gross_profit, gross_loss = sum(wins), abs(sum(losses))
    equity, peak, max_dd = 0.0, 0.0, 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    return {
        "trades": len(values), "wins": len(wins), "losses": len(losses),
        "win_rate_pct": round(100 * len(wins) / len(values), 2),
        "gross_expectancy_pips": round(mean(values), 3),
        "gross_profit_factor": round(gross_profit / gross_loss, 3) if gross_loss else None,
        "gross_max_drawdown_pips": round(max_dd, 3),
        "best_trade_share_pct": round(100 * max(values) / gross_profit, 2) if gross_profit else None,
        "net_performance": "UNAVAILABLE",
        "sample_status": "DESCRIPTIVE_ONLY_NO_CALIBRATION",
    }


def replay(symbol: str, bid_path: Path, ask_path: Path) -> dict:
    bid_map, ask_map = load_csv(bid_path), load_csv(ask_path)
    bid_rows, ask_rows, quality = join_bid_ask(bid_map, ask_map)
    if len(bid_rows) < 1000:
        raise ValueError(f"{symbol}: only {len(bid_rows)} usable aligned M15 rows")
    if [x.time for x in bid_rows] != [x.time for x in ask_rows]:
        raise ValueError(f"{symbol}: Bid/Ask timestamps are not exactly aligned")

    n = len(bid_rows)
    fold_size = n // FOLDS
    trades_by_fold: dict[str, list[dict]] = {f"F{i+1}": [] for i in range(FOLDS)}
    last_exit_by_motor: dict[str, int] = {}
    # Precompute completed H1 bars once. The cursor exposes only H1 bars whose
    # closing timestamp is <= the current M15 decision timestamp.
    h1_all = completed_h1(bid_rows)
    h1_cursor = 0
    h1_end_times = [bar.time + H1_MS for bar in h1_all]
    for i in range(WARMUP_BARS, n - 2):
        ts = bid_rows[i].time
        fold = min(FOLDS - 1, i // fold_size)
        fold_start = fold * fold_size
        fold_end = min(n, (fold + 1) * fold_size)
        # 5-day embargo after each fold boundary; require full maximum holding window inside fold.
        if i < fold_start + WARMUP_BARS or i >= fold_end - (MAX_HOLD_MS // M15_MS):
            continue
        history_start = max(0, i - 160)
        m15 = bid_rows[history_start:i + 1]
        if bid_rows[i].time - bid_rows[i - 1].time != M15_MS:
            continue
        recent_m15 = bid_rows[max(0, i - 8):i + 1]
        if len(recent_m15) != 9 or any(b.time - a.time != M15_MS for a, b in zip(recent_m15, recent_m15[1:])):
            continue
        decision_time_ms = ts + M15_MS
        while h1_cursor < len(h1_all) and h1_end_times[h1_cursor] <= decision_time_ms:
            h1_cursor += 1
        h1 = h1_all[max(0, h1_cursor - 24):h1_cursor]
        if len(h1) < 21 or any(b.time - a.time != H1_MS for a, b in zip(h1[-21:], h1[-21:][1:])):
            continue
        if i + 1 >= n or bid_rows[i + 1].time - bid_rows[i].time != M15_MS:
            continue
        current = bid_rows[i]
        ask_current = ask_rows[i]
        market = SimpleNamespace(
            symbol=symbol, bid=current.close, ask=ask_current.close,
            data_age_seconds=0.0, m15=m15, h1=h1, h4=[], d1=[],
        )
        result = analyze_eu_gu_overlay(market, {"now_ms": decision_time_ms})
        if result.get("state") == "WAIT":
            continue
        for signal in result.get("signals", []):
            motor = str(signal.get("engine") or "")
            if not motor or i <= last_exit_by_motor.get(motor, -1):
                continue
            signal = dict(signal)
            signal["_signal_ts_ms"] = ts + M15_MS
            # Fill is next M15 open. Full holding horizon must stay inside this test fold.
            future_end = min(fold_end, i + 1 + int(signal.get("expires_minutes", 240) / 15))
            future_bid = bid_rows[i + 1:future_end]
            future_ask = ask_rows[i + 1:future_end]
            trade = evaluate_trade(signal, future_bid, future_ask, float(signal["pip_size"]))
            if trade:
                trades_by_fold[f"F{fold+1}"].append(trade)
                last_exit_by_motor[motor] = next(
                    (j for j in range(i + 1, future_end) if bid_rows[j].time >= trade["exit_ts_ms"]),
                    future_end - 1,
                )
    folds = {name: {"metrics": summarize(rows), "trades": rows}
             for name, rows in trades_by_fold.items()}
    all_trades = [trade for rows in trades_by_fold.values() for trade in rows]
    by_motor = {}
    for motor in ("BREAKOUT", "MOMENTUM", "SESSION_BREAKOUT"):
        selected = [x for x in all_trades if x["motor"] == motor]
        by_motor[motor] = summarize(selected)
    return {
        "symbol": symbol, "data_quality": quality, "usable_m15_rows": n,
        "fold_method": "SIX_CHRONOLOGICAL_FIXED_PARAMETER_EVALUATION_BLOCKS",
        "fold_policy": "24h causal warm-up at each fold start; only trades with complete declared holding horizon contained within the same fold are evaluated; incomplete horizon is right-censored and excluded",
        "folds": folds, "by_motor": by_motor, "aggregate_gross": summarize(all_trades),
        "cost_policy": "Spread embedded in BID/ASK fills; commission/slippage/swap unavailable; net metrics withheld",
        "validation_status": "RESEARCH_ONLY_NOT_SCIENTIFICALLY_APPROVED",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--history-dir", type=Path, default=Path("history"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/pr149_eu_gu_direct_replay.json"))
    args = parser.parse_args()
    specs = {
        "EURUSD": ("eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv", "eurusd-m15-ask-2y.csv"),
        "GBPUSD": ("gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv", "gbpusd-m15-ask-2y.csv"),
    }
    report = {
        "report_type": "DIRECT_OVERLAY_REPLAY",
        "model": "elia-quant-eu-gu-overlay-v1.0",
        "generated_by": "scripts/replay_eu_gu_overlay.py",
        "parameters_fitted_on_test": False,
        "oos_claim": False,
        "pairs": {
            symbol: replay(symbol, args.history_dir / bid, args.history_dir / ask)
            for symbol, (bid, ask) in specs.items()
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    console_summary = {
        symbol: {
            "aggregate_gross": pair["aggregate_gross"],
            "by_motor": pair["by_motor"],
            "folds": {name: data["metrics"] for name, data in pair["folds"].items()},
        }
        for symbol, pair in report["pairs"].items()
    }
    print(json.dumps(console_summary, indent=2))


if __name__ == "__main__":
    main()
