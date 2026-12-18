"""Causal BID/ASK replay of ELIA QUANT's read-only four-family market-structure shadow.

This runner evaluates only shadow directional candidates. It does not call the live
signal generator, Meta-Controller, Workspace, or execution path. M5 history is not
present in the checked-in source set, so SCALP is explicitly reported unavailable.
"""
from __future__ import annotations

import argparse
import json
import math
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path
from statistics import mean
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for import_path in (str(REPO_ROOT), str(SCRIPT_DIR)):
    if import_path not in sys.path:
        sys.path.insert(0, import_path)

from replay_eu_gu_overlay import Bar, load_csv, join_bid_ask
from app.quant_lab.market_structure_shadow import (
    _candidate_review, _opportunity_scan, _timeframe_analysis,
)

M15_MS = 15 * 60_000
TIMEFRAME_MS = {"H1": 60 * 60_000, "H4": 4 * 60 * 60_000, "D1": 24 * 60 * 60_000}
BARS_PER_BUCKET = {"H1": 4, "H4": 16, "D1": 96}
HORIZON_MINUTES = {"SWING": 2_880, "MULTI_DAY": 10_080, "REVERSAL": 240}
PIP_SIZE = 0.0001
FOLDS = 6


def aggregate_complete(rows: list[Bar], timeframe: str) -> list[Bar]:
    """Aggregate only complete, contiguous UTC buckets from closed M15 bars."""
    width = TIMEFRAME_MS[timeframe]
    expected_count = BARS_PER_BUCKET[timeframe]
    buckets: dict[int, list[Bar]] = defaultdict(list)
    for row in rows:
        buckets[row.time // width].append(row)
    result: list[Bar] = []
    for bucket, group in sorted(buckets.items()):
        group.sort(key=lambda item: item.time)
        expected = [bucket * width + n * M15_MS for n in range(expected_count)]
        if len(group) != expected_count or [x.time for x in group] != expected:
            continue
        result.append(Bar(
            bucket * width, group[0].open,
            max(x.high for x in group), min(x.low for x in group), group[-1].close,
        ))
    return result


def _frame_dict(rows: list[Bar]) -> list[dict[str, float]]:
    return [{"open": x.open, "high": x.high, "low": x.low, "close": x.close} for x in rows]


def _pip_value(symbol: str) -> float:
    return 0.01 if "JPY" in symbol.upper() else PIP_SIZE


def _evaluate(
    family: str, direction: str, entry: float, stop: float, target: float,
    bid_future: list[Bar], ask_future: list[Bar], signal_time: int, pip: float,
) -> dict | None:
    """Conservative executable-side outcome; right-censor incomplete horizons."""
    if not bid_future or len(bid_future) != len(ask_future):
        return None
    horizon_ms = HORIZON_MINUTES[family] * 60_000
    end_time = bid_future[0].time + horizon_ms
    is_buy = direction == "BUY"
    previous_time = None
    exit_price = None
    exit_time = None
    outcome = None
    last_pair = None
    mfe = 0.0
    mae = 0.0

    for bid, ask in zip(bid_future, ask_future):
        if bid.time > end_time:
            break
        if previous_time is not None and bid.time - previous_time != M15_MS:
            executable_open = bid.open if is_buy else ask.open
            if (is_buy and executable_open <= stop) or (not is_buy and executable_open >= stop):
                outcome = "GAP_STOP"
            elif (is_buy and executable_open >= target) or (not is_buy and executable_open <= target):
                outcome = "GAP_TARGET"
            else:
                outcome = "DATA_GAP_EXIT"
            exit_price, exit_time = executable_open, bid.time
            break
        previous_time = bid.time
        last_pair = (bid, ask)

        if is_buy:
            mfe = max(mfe, (bid.high - entry) / pip)
            mae = max(mae, (entry - bid.low) / pip)
            stop_hit, target_hit = bid.low <= stop, bid.high >= target
        else:
            mfe = max(mfe, (entry - ask.low) / pip)
            mae = max(mae, (ask.high - entry) / pip)
            stop_hit, target_hit = ask.high >= stop, ask.low <= target

        if stop_hit and target_hit:
            outcome, exit_price, exit_time = "STOP_AMBIGUOUS_BAR_CONSERVATIVE", stop, bid.time
            break
        if stop_hit:
            outcome, exit_price, exit_time = "STOP", stop, bid.time
            break
        if target_hit:
            outcome, exit_price, exit_time = "STRUCTURE_TARGET", target, bid.time
            break

    if exit_price is None:
        if last_pair is None or last_pair[0].time < end_time:
            return None
        bid, ask = last_pair
        outcome = "TIME_EXIT"
        exit_price = bid.close if is_buy else ask.close
        exit_time = bid.time

    gross = ((exit_price - entry) if is_buy else (entry - exit_price)) / pip
    return {
        "family": family, "direction": direction, "signal_time_ms": signal_time,
        "entry_time_ms": bid_future[0].time, "exit_time_ms": exit_time,
        "entry": round(entry, 6), "stop": round(stop, 6), "target": round(target, 6),
        "exit": round(exit_price, 6), "outcome": outcome,
        "gross_pips": round(gross, 3), "mfe_pips": round(mfe, 3),
        "mae_pips": round(mae, 3), "net_pips": None,
        "net_status": "UNAVAILABLE_COMMISSION_SLIPPAGE_SWAP",
    }


def _metrics(trades: list[dict]) -> dict:
    if not trades:
        return {"trades": 0, "sample_status": "NO_RESOLVED_TRADES"}
    values = [float(x["gross_pips"]) for x in trades]
    wins = [x for x in values if x > 0]
    losses = [x for x in values if x < 0]
    gp, gl = sum(wins), abs(sum(losses))
    equity = peak = drawdown = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    return {
        "trades": len(values), "wins": len(wins), "losses": len(losses),
        "win_rate_pct": round(100 * len(wins) / len(values), 2),
        "gross_expectancy_pips": round(mean(values), 3),
        "gross_profit_factor": round(gp / gl, 3) if gl else None,
        "gross_max_drawdown_pips": round(drawdown, 3),
        "mean_mfe_pips": round(mean(x["mfe_pips"] for x in trades), 3),
        "mean_mae_pips": round(mean(x["mae_pips"] for x in trades), 3),
        "net_performance": "UNAVAILABLE",
        "sample_status": "DESCRIPTIVE_NOT_CALIBRATED",
    }


def replay_symbol(symbol: str, bid_path: Path, ask_path: Path) -> dict:
    bid_map, ask_map = load_csv(bid_path), load_csv(ask_path)
    bid, ask, quality = join_bid_ask(bid_map, ask_map)
    if [x.time for x in bid] != [x.time for x in ask]:
        raise ValueError(f"{symbol}: BID/ASK timestamp mismatch")
    if len(bid) < 2_000:
        raise ValueError(f"{symbol}: insufficient aligned M15 history")

    derived = {tf: aggregate_complete(bid, tf) for tf in ("H1", "H4", "D1")}
    derived_end = {tf: [x.time + TIMEFRAME_MS[tf] for x in rows] for tf, rows in derived.items()}
    fold_size = len(bid) // FOLDS
    candidates = defaultdict(int)
    priced = defaultdict(int)
    unpriced = defaultdict(int)
    trades_by_family = defaultdict(list)
    trades_by_fold = defaultdict(list)
    right_censored = defaultdict(int)
    next_allowed: dict[tuple[str, str], int] = {}
    raw_events = []
    frame_cache = {"M5": _timeframe_analysis([])}
    frame_cache_keys: dict[str, tuple[int, int | None]] = {}

    # M15-only data cannot substantiate the M5 input required by the live SCALP
    # generator; no M5 candles are fabricated and SCALP remains unavailable.
    # Cache higher-timeframe analysis until a newly completed bar arrives.
    for i in range(len(bid) - 2):
        current, current_ask = bid[i], ask[i]
        decision_time = current.time + M15_MS
        if i and current.time - bid[i - 1].time != M15_MS:
            continue
        next_bid, next_ask = bid[i + 1], ask[i + 1]
        if next_bid.time - current.time != M15_MS:
            continue

        m15_rows = bid[max(0, i - 300):i + 1]
        m15_key = (len(m15_rows), m15_rows[-1].time if m15_rows else None)
        if frame_cache_keys.get("M15") != m15_key:
            frame_cache["M15"] = _timeframe_analysis(_frame_dict(m15_rows))
            frame_cache_keys["M15"] = m15_key

        enough = True
        for tf in ("H1", "H4", "D1"):
            stop = bisect_right(derived_end[tf], decision_time)
            rows = derived[tf][max(0, stop - 240):stop]
            if len(rows) < 20:
                enough = False
                continue
            key = (stop, rows[-1].time if rows else None)
            if frame_cache_keys.get(tf) != key:
                frame_cache[tf] = _timeframe_analysis(_frame_dict(rows))
                frame_cache_keys[tf] = key
        if not enough:
            continue

        # Candidate review uses the next executable open and remains diagnostic.
        review_inputs = []
        for family in ("SWING", "MULTI_DAY", "REVERSAL"):
            for direction in ("BUY", "SELL"):
                entry = next_ask.open if direction == "BUY" else next_bid.open
                review_inputs.append({
                    "id": f"{symbol}-{family}-{direction}-{decision_time}",
                    "cycle": family, "direction": direction, "entry": entry,
                })
        spread = current_ask.close - current.close
        scans = {x["cycle"]: x for x in _opportunity_scan(frame_cache)}
        reviews = {
            (x["cycle"], x["direction"]): x
            for x in (_candidate_review(signal, frame_cache, spread)
                      for signal in review_inputs)
        }

        fold = min(FOLDS - 1, i // fold_size)
        fold_end = min(len(bid), (fold + 1) * fold_size)
        for family in ("SWING", "MULTI_DAY", "REVERSAL"):
            scan = scans[family]
            for candidate in scan.get("directional_candidates", []):
                direction = candidate["direction"]
                candidates[family] += 1
                cooldown_key = (family, direction)
                if decision_time < next_allowed.get(cooldown_key, 0):
                    continue
                review = reviews.get((family, direction), {})
                stop = review.get("structural_stop_candidate")
                target = review.get("next_structure_target_candidate")
                entry = next_ask.open if direction == "BUY" else next_bid.open
                valid = (
                    isinstance(stop, (int, float)) and isinstance(target, (int, float))
                    and (stop < entry < target if direction == "BUY" else target < entry < stop)
                )
                if not valid:
                    unpriced[family] += 1
                    raw_events.append({
                        "family": family, "direction": direction, "signal_time_ms": decision_time,
                        "state": "CANDIDATE_NO_VALID_STRUCTURAL_STOP_AND_TARGET",
                        "evidence": candidate["evidence"],
                    })
                    continue

                priced[family] += 1
                horizon_bars = HORIZON_MINUTES[family] // 15
                if i + 1 + horizon_bars + 1 > fold_end:
                    right_censored[family] += 1
                    continue
                future_end = i + 1 + horizon_bars + 1
                future_bid, future_ask = bid[i + 1:future_end], ask[i + 1:future_end]
                trade = _evaluate(
                    family, direction, entry, float(stop), float(target),
                    future_bid, future_ask, decision_time, _pip_value(symbol),
                )
                if trade is None:
                    right_censored[family] += 1
                    continue
                trade["evidence"] = candidate["evidence"]
                trade["fold"] = f"F{fold + 1}"
                trades_by_family[family].append(trade)
                trades_by_fold[(family, f"F{fold + 1}")].append(trade)
                next_allowed[cooldown_key] = trade["exit_time_ms"]

    output = {}
    for family in ("SCALP", "SWING", "MULTI_DAY", "REVERSAL"):
        if family == "SCALP":
            output[family] = {
                "status": "NOT_EVALUATED_M5_HISTORY_UNAVAILABLE",
                "candidate_count": 0, "trades": 0,
            }
            continue
        trades = trades_by_family[family]
        output[family] = {
            "status": "RESEARCH_ONLY",
            "candidate_count": candidates[family],
            "structurally_priced_candidates": priced[family],
            "candidates_without_valid_structural_levels": unpriced[family],
            "right_censored_candidates": right_censored[family],
            "metrics": _metrics(trades),
            "by_fold": {
                f"F{fold_index + 1}": _metrics(trades_by_fold[(family, f"F{fold_index + 1}")])
                for fold_index in range(FOLDS)
            },
            "trades": trades,
        }
    return {
        "symbol": symbol, "data_quality": quality,
        "m15_rows": len(bid),
        "derived_bars": {tf: len(rows) for tf, rows in derived.items()},
        "fold_method": "SIX_CHRONOLOGICAL_FIXED_RULE_EVALUATION_BLOCKS",
        "entry_policy": "next M15 executable open; BUY at ASK, SELL at BID",
        "exit_policy": "structural stop/next confirmed swing target; executable opposite side; same-bar ambiguity resolves to stop; full holding horizon required for TIME_EXIT",
        "cost_policy": "BID/ASK spread embedded in fills; commission/slippage/swap unavailable; net metrics withheld",
        "families": output,
        "validation_status": "SHADOW_RESEARCH_ONLY_NOT_SCIENTIFICALLY_APPROVED",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--history-dir", type=Path, default=Path("history"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/four_family_shadow_replay.json"))
    args = parser.parse_args()
    specs = {
        "EURUSD": ("eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv", "eurusd-m15-ask-2y.csv"),
        "GBPUSD": ("gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv", "gbpusd-m15-ask-2y.csv"),
    }
    report = {
        "report_type": "ELIA_QUANT_FOUR_FAMILY_SHADOW_REPLAY",
        "parameters_optimized": False, "oos_claim": False,
        "symbols": {
            symbol: replay_symbol(symbol, args.history_dir / bid_file, args.history_dir / ask_file)
            for symbol, (bid_file, ask_file) in specs.items()
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        symbol: {family: data.get("metrics", data) for family, data in pair["families"].items()}
        for symbol, pair in report["symbols"].items()
    }, indent=2))


if __name__ == "__main__":
    main()
