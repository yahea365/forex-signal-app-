"""Post-replay exit-geometry diagnostics; research only, never changes live signals.

Consumes the causal replay ledger and the same real M15 BID/ASK history. It measures
pre-entry context, counterfactual fixed-R targets, and post-exit continuation. The
fixed-R grid is a sensitivity experiment, not a proposed trading rule or optimizer.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean

from replay_four_family_shadow import Bar, load_csv, join_bid_ask, HORIZON_MINUTES

R_GRID = (0.50, 0.75, 1.00, 1.25, 1.50, 2.00)
M15_MS = 15 * 60_000


def _side_prices(bid: Bar, ask: Bar, direction: str):
    if direction == "BUY":
        return bid.open, bid.high, bid.low, bid.close
    return ask.open, ask.high, ask.low, ask.close


def _counterfactual(entry: float, stop: float, risk: float, direction: str,
                    bid_rows: list[Bar], ask_rows: list[Bar], pip: float) -> dict:
    if risk <= 0 or not bid_rows or len(bid_rows) != len(ask_rows):
        return {"status": "INVALID_INPUT"}
    sign = 1.0 if direction == "BUY" else -1.0
    target = entry + sign * risk
    for bid, ask in zip(bid_rows, ask_rows):
        op, hi, lo, _ = _side_prices(bid, ask, direction)
        stop_hit = lo <= stop if direction == "BUY" else hi >= stop
        target_hit = hi >= target if direction == "BUY" else lo <= target
        if stop_hit and target_hit:
            return {"status": "STOP_AMBIGUOUS_BAR_CONSERVATIVE",
                    "gross_pips": round((stop - entry) * sign / pip, 3)}
        if stop_hit:
            return {"status": "STOP", "gross_pips": round((stop - entry) * sign / pip, 3)}
        if target_hit:
            return {"status": "TARGET", "gross_pips": round(risk / pip, 3)}
    _, _, _, close = _side_prices(bid_rows[-1], ask_rows[-1], direction)
    return {"status": "TIME_EXIT", "gross_pips": round((close - entry) * sign / pip, 3)}


def _pre_entry_context(bid: list[Bar], index: int, entry: float, direction: str, pip: float) -> dict:
    result = {}
    for lookback in (1, 4, 16, 32):
        if index - lookback < 0:
            result[f"return_{lookback}_bars_pips"] = None
            continue
        prior = bid[index - lookback].close
        signed = (entry - prior) / pip * (1 if direction == "BUY" else -1)
        result[f"return_{lookback}_bars_pips"] = round(signed, 3)
    window = bid[max(0, index - 32):index]
    if window:
        low = min(x.low for x in window)
        high = max(x.high for x in window)
        result["entry_position_in_prior_32bar_range"] = (
            round((entry - low) / (high - low), 4) if high > low else None
        )
    else:
        result["entry_position_in_prior_32bar_range"] = None
    return result


def _post_exit_excursion(bid: list[Bar], ask: list[Bar], start: int, end: int,
                         exit_price: float, direction: str, pip: float) -> dict:
    future_bid, future_ask = bid[start:end], ask[start:end]
    if not future_bid:
        return {"status": "NO_POST_EXIT_DATA"}
    if direction == "BUY":
        favorable = max(x.high for x in future_bid) - exit_price
        adverse = exit_price - min(x.low for x in future_bid)
    else:
        favorable = exit_price - min(x.low for x in future_ask)
        adverse = max(x.high for x in future_ask) - exit_price
    return {"status": "OBSERVED_POST_EXIT_PATH",
            "post_exit_favorable_excursion_pips": round(max(0.0, favorable) / pip, 3),
            "post_exit_adverse_excursion_pips": round(max(0.0, adverse) / pip, 3),
            "bars_observed": len(future_bid)}


def analyze_symbol(symbol: str, report: dict, bid_path: Path, ask_path: Path) -> dict:
    bid_map, ask_map = load_csv(bid_path), load_csv(ask_path)
    bid, ask, quality = join_bid_ask(bid_map, ask_map)
    index_by_time = {bar.time: i for i, bar in enumerate(bid)}
    pip = 0.01 if "JPY" in symbol.upper() else 0.0001
    family_results = {}
    for family, family_data in report["symbols"][symbol]["families"].items():
        if family == "SCALP":
            family_results[family] = {"status": "NOT_EVALUATED_M5_UNAVAILABLE"}
            continue
        rows = []
        scenarios = {str(r): [] for r in R_GRID}
        for trade in family_data.get("trades", []):
            i = index_by_time.get(int(trade["entry_time_ms"]))
            if i is None:
                continue
            horizon = HORIZON_MINUTES[family] // 15
            end = min(len(bid), i + horizon + 1)
            direction = trade["direction"]
            entry, stop = float(trade["entry"]), float(trade["stop"])
            risk = abs(entry - stop)
            row = {
                "signal_time_ms": trade["signal_time_ms"],
                "entry_time_ms": trade["entry_time_ms"],
                "exit_time_ms": trade["exit_time_ms"],
                "direction": direction,
                "entry": entry, "stop": stop, "structural_target": float(trade["target"]),
                "stop_distance_pips": round(risk / pip, 3),
                "structural_target_distance_pips": round(abs(float(trade["target"]) - entry) / pip, 3),
                "structural_target_to_stop_ratio": round(abs(float(trade["target"]) - entry) / risk, 4) if risk else None,
                "pre_entry": _pre_entry_context(bid, i, entry, direction, pip),
            }
            exit_i = index_by_time.get(int(trade["exit_time_ms"]), i)
            row["post_exit"] = _post_exit_excursion(
                bid, ask, exit_i + 1, min(len(bid), exit_i + horizon + 1),
                float(trade["exit"]), direction, pip,
            )
            future_bid, future_ask = bid[i:end], ask[i:end]
            for multiple in R_GRID:
                result = _counterfactual(entry, stop, risk * multiple, direction,
                                         future_bid, future_ask, pip)
                scenarios[str(multiple)].append(result)
            rows.append(row)
        scenario_summary = {}
        for multiple, values in scenarios.items():
            resolved = [x for x in values if x.get("gross_pips") is not None]
            scenario_summary[multiple] = {
                "resolved": len(resolved),
                "win_rate_pct": round(100 * sum(x["gross_pips"] > 0 for x in resolved) / len(resolved), 2) if resolved else None,
                "gross_expectancy_pips": round(mean(x["gross_pips"] for x in resolved), 3) if resolved else None,
                "outcomes": {status: sum(x["status"] == status for x in values)
                             for status in sorted({x["status"] for x in values})},
                "interpretation": "COUNTERFACTUAL_FIXED_R_SENSITIVITY_NOT_STRUCTURAL_TARGET",
            }
        ratios = [x["structural_target_to_stop_ratio"] for x in rows
                  if x["structural_target_to_stop_ratio"] is not None]
        family_results[family] = {
            "status": "SHADOW_DIAGNOSTIC_ONLY",
            "trades_analyzed": len(rows),
            "median_structural_target_to_stop_ratio": (
                sorted(ratios)[len(ratios)//2] if ratios else None
            ),
            "fixed_r_sensitivity": scenario_summary,
            "trade_diagnostics": rows,
            "limitations": [
                "Fixed-R targets are counterfactual sensitivity levels, not confirmed next structural swings.",
                "Commission, slippage and swap remain unavailable; all results are gross.",
                "No entry/exit/live signal is changed; no OOS or profitability claim is made.",
            ],
        }
    return {"symbol": symbol, "data_quality": quality, "families": family_results}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--history-dir", type=Path, default=Path("history"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/exit_geometry_diagnostics.json"))
    args = parser.parse_args()
    report = json.loads(args.replay.read_text(encoding="utf-8"))
    files = {
        "EURUSD": ("eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv", "eurusd-m15-ask-2y.csv"),
        "GBPUSD": ("gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv", "gbpusd-m15-ask-2y.csv"),
    }
    output = {
        "report_type": "ELIA_QUANT_SHADOW_EXIT_GEOMETRY_DIAGNOSTICS",
        "research_only": True, "changes_live_signals": False,
        "symbols": {
            symbol: analyze_symbol(symbol, report,
                args.history_dir / pair[0], args.history_dir / pair[1])
            for symbol, pair in files.items()
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({s: {f: {"trades": d.get("trades_analyzed"),
        "rr_median": d.get("median_structural_target_to_stop_ratio")}
        for f, d in x["families"].items()} for s, x in output["symbols"].items()}, indent=2))


if __name__ == "__main__":
    main()
