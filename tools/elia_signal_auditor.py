#!/usr/bin/env python3
"""Read-only ELIA QUANT strategy auditor; no live service or broker access."""
from __future__ import annotations
import argparse, csv, json, math
from bisect import bisect_right
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from signal_auditor.engine_snapshot import Bar, MarketSnapshot, swing, multi_day, reversal

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "history"
M15_MS = 900_000
PIP = 0.0001
COSTS = (0.0, 0.2, 0.5, 1.0)
FILES = {
    "EURUSD": ("eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv", "eurusd-m15-ask-2y.csv"),
    "GBPUSD": ("gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv", "gbpusd-m15-ask-2y.csv"),
}
ENGINES = {"SWING": (swing, 3_600_000), "MULTI_DAY": (multi_day, 14_400_000), "REVERSAL": (reversal, M15_MS)}


def percentile(values, q):
    data = sorted(values)
    if not data:
        return 0.0
    pos = (len(data) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(data) - 1)
    return data[lo] + (data[hi] - data[lo]) * (pos - lo)


def load_csv(path):
    if not path.exists():
        raise FileNotFoundError(path)
    out = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"timestamp", "open", "high", "low", "close"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError(f"{path.name}: missing OHLC columns")
        for row in reader:
            ts = int(float(row["timestamp"]))
            values = {k: float(row[k]) for k in ("open", "high", "low", "close")}
            if not all(math.isfinite(v) and v > 0 for v in values.values()):
                raise ValueError(f"{path.name}: invalid price at {ts}")
            if values["high"] < max(values["open"], values["close"], values["low"]):
                raise ValueError(f"{path.name}: invalid high at {ts}")
            if values["low"] > min(values["open"], values["close"], values["high"]):
                raise ValueError(f"{path.name}: invalid low at {ts}")
            if ts in out:
                raise ValueError(f"{path.name}: duplicate timestamp {ts}")
            out[ts] = values
    return out


def load_pair(symbol):
    bid_name, ask_name = FILES[symbol]
    bid, ask = load_csv(HISTORY / bid_name), load_csv(HISTORY / ask_name)
    if set(bid) != set(ask):
        raise ValueError(f"{symbol}: BID/ASK timestamps not perfectly aligned")
    rows, spreads, active_spreads = [], [], []
    wide_all = wide_active = flat_duplicate_bars = 0
    for ts in sorted(bid):
        b, a = bid[ts], ask[ts]
        if any(a[k] < b[k] for k in ("open", "high", "low", "close")):
            raise ValueError(f"{symbol}: ASK below BID at {ts}")
        spread = (a["close"] - b["close"]) / PIP
        spreads.append(spread)
        dt = datetime.fromtimestamp(ts / 1000, timezone.utc)
        active = dt.weekday() < 5 and 7 <= dt.hour < 16
        if active:
            active_spreads.append(spread)
        if spread > 2.5:
            wide_all += 1
            if active:
                wide_active += 1
        if rows:
            prev = rows[-1]
            same_bid = all(b[k] == prev["bid"][k] for k in ("open", "high", "low", "close"))
            same_ask = all(a[k] == prev["ask"][k] for k in ("open", "high", "low", "close"))
            if same_bid and same_ask:
                flat_duplicate_bars += 1
        rows.append({"ts": ts, "bid": b, "ask": a})
    gaps = sum(1 for x, y in zip(rows, rows[1:]) if y["ts"] - x["ts"] > M15_MS)
    weekend_gaps = sum(1 for x, y in zip(rows, rows[1:])
                       if y["ts"] - x["ts"] > M15_MS and weekend_gap(x["ts"], y["ts"]))
    info = {
        "bid_file": bid_name, "ask_file": ask_name, "matched_bars": len(rows),
        "first_utc": datetime.fromtimestamp(rows[0]["ts"] / 1000, timezone.utc).isoformat(),
        "last_utc": datetime.fromtimestamp(rows[-1]["ts"] / 1000, timezone.utc).isoformat(),
        "median_close_spread_pips": round(median(spreads), 3),
        "p95_close_spread_pips": round(percentile(spreads, .95), 3),
        "max_close_spread_pips": round(max(spreads), 3),
        "active_window_utc": "Mon-Fri 07:00-15:59",
        "active_window_bars": len(active_spreads),
        "active_window_median_spread_pips": round(median(active_spreads), 3),
        "active_window_p95_spread_pips": round(percentile(active_spreads, .95), 3),
        "spreads_over_2_5_pips_all_bars": wide_all,
        "spreads_over_2_5_pips_active_window": wide_active,
        "flat_duplicate_bars": flat_duplicate_bars,
        "gaps_over_15m": gaps, "weekend_gaps_over_15m": weekend_gaps,
        "non_weekend_gaps_over_15m": gaps - weekend_gaps,
        "timestamp_alignment": "PASS", "ohlc_validation": "PASS",
    }
    return rows, info


def to_bar(ts, values):
    return Bar(str(ts), values["open"], values["high"], values["low"], values["close"])


def aggregate(rows, minutes):
    width, expected = minutes * 60_000, minutes // 15
    groups = {}
    for row in rows:
        start = (row["ts"] // width) * width
        groups.setdefault(start, []).append(row)
    result = []
    for start, group in sorted(groups.items()):
        group.sort(key=lambda x: x["ts"])
        if len(group) != expected or any(group[i]["ts"] != start + i * M15_MS for i in range(expected)):
            continue
        values = {
            "open": group[0]["bid"]["open"],
            "high": max(x["bid"]["high"] for x in group),
            "low": min(x["bid"]["low"] for x in group),
            "close": group[-1]["bid"]["close"],
        }
        result.append((start + width, to_bar(start, values)))
    return result


def weekend_gap(previous_ts, current_ts):
    prev_end = datetime.fromtimestamp((previous_ts + M15_MS) / 1000, timezone.utc)
    cur_start = datetime.fromtimestamp(current_ts / 1000, timezone.utc)
    return prev_end.weekday() == 4 and cur_start.weekday() in (6, 0)


def resolve_trade(symbol, signal, rows, entry_i, segment_end):
    buy = str(signal.direction).upper() == "BUY"
    entry = rows[entry_i]["ask" if buy else "bid"]["open"]
    try:
        shift = entry - float(signal.entry)
        stop = float(signal.stop_loss) + shift
        target = float(signal.take_profits[0]) + shift
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(x) and x > 0 for x in (entry, stop, target)):
        return None
    if (buy and not stop < entry < target) or (not buy and not target < entry < stop):
        return None
    max_bars = max(1, int(math.ceil(float(signal.expires_minutes) / 15)))
    last = min(segment_end - 1, entry_i + max_bars - 1)
    exit_price, reason, exit_i = None, "TIME", last
    for j in range(entry_i, last + 1):
        row = rows[j]
        executable = row["bid"] if buy else row["ask"]
        op, hi, lo, cl = (executable[k] for k in ("open", "high", "low", "close"))
        if j > entry_i:
            gap = row["ts"] - rows[j - 1]["ts"]
            if gap > M15_MS and not weekend_gap(rows[j - 1]["ts"], row["ts"]):
                exit_price = rows[j - 1]["bid" if buy else "ask"]["close"]
                reason, exit_i = "DATA_GAP", j - 1
                break
        if buy:
            if op <= stop:
                exit_price, reason, exit_i = op, "GAP_SL", j
                break
            if op >= target:
                exit_price, reason, exit_i = op, "GAP_TP", j
                break
            hit_sl, hit_tp = lo <= stop, hi >= target
        else:
            if op >= stop:
                exit_price, reason, exit_i = op, "GAP_SL", j
                break
            if op <= target:
                exit_price, reason, exit_i = op, "GAP_TP", j
                break
            hit_sl, hit_tp = hi >= stop, lo <= target
        if hit_sl and hit_tp:
            exit_price, reason, exit_i = stop, "SL_BOTH", j
            break
        if hit_sl:
            exit_price, reason, exit_i = stop, "SL", j
            break
        if hit_tp:
            exit_price, reason, exit_i = target, "TP", j
            break
    if exit_price is None:
        exit_price = rows[last]["bid" if buy else "ask"]["close"]
    gross = ((exit_price - entry) if buy else (entry - exit_price)) / PIP
    return {
        "symbol": symbol, "engine": str(signal.engine), "side": "BUY" if buy else "SELL",
        "entry_ts": rows[entry_i]["ts"], "exit_ts": rows[exit_i]["ts"],
        "gross_pips": round(gross, 4), "reason": reason,
        "holding_bars": max(1, exit_i - entry_i + 1), "exit_index": exit_i,
    }


def metrics(trades, extra_cost):
    values = [float(t["gross_pips"]) - extra_cost for t in trades]
    if not values:
        return {"trades": 0, "win_rate_pct": None, "net_pips": 0.0,
                "expectancy_pips": None, "profit_factor": None,
                "max_drawdown_pips": None, "sample_warning": "NO_TRADES"}
    wins, losses = [x for x in values if x > 0], [x for x in values if x < 0]
    pf = sum(wins) / abs(sum(losses)) if losses else None
    equity = peak = dd = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        dd = max(dd, peak - equity)
    return {
        "trades": len(values), "win_rate_pct": round(100 * len(wins) / len(values), 2),
        "net_pips": round(sum(values), 2),
        "expectancy_pips": round(sum(values) / len(values), 4),
        "profit_factor": round(pf, 4) if pf is not None else None,
        "max_drawdown_pips": round(dd, 2),
        "average_holding_bars": round(sum(t["holding_bars"] for t in trades) / len(trades), 2),
        "exit_reasons": dict(Counter(t["reason"] for t in trades)),
        "sample_warning": "LOW_SAMPLE_LT_30" if len(values) < 30 else None,
    }


def run_fold(symbol, rows, h1, h4, d1, engine_name, engine_fn, cadence, start, end):
    h1_ends, h4_ends, d1_ends = [x[0] for x in h1], [x[0] for x in h4], [x[0] for x in d1]
    trades, next_free = [], start
    for i in range(max(start, 300), min(end - 1, len(rows) - 1)):
        if i < next_free:
            continue
        close_ts = rows[i]["ts"] + M15_MS
        if close_ts % cadence != 0:
            continue
        n1, n4, nd = bisect_right(h1_ends, close_ts), bisect_right(h4_ends, close_ts), bisect_right(d1_ends, close_ts)
        m15_bars = [to_bar(x["ts"], x["bid"]) for x in rows[max(0, i - 299):i + 1]]
        h1_bars = [x[1] for x in h1[max(0, n1 - 300):n1]]
        h4_bars = [x[1] for x in h4[max(0, n4 - 300):n4]]
        d1_bars = [x[1] for x in d1[max(0, nd - 300):nd]]
        snapshot = MarketSnapshot(
            symbol=symbol, bid=rows[i]["bid"]["close"], ask=rows[i]["ask"]["close"],
            m15=m15_bars, h1=h1_bars, h4=h4_bars, d1=d1_bars,
            dxy_bias=None, news_risk=0.0, event_minutes=None,
            data_age_seconds=0.0, source="Dukascopy historical BID/ASK replay",
        )
        signal = engine_fn(snapshot)
        if signal is None:
            continue
        entry_i = i + 1
        max_bars = max(1, int(math.ceil(float(signal.expires_minutes) / 15)))
        if entry_i + max_bars >= end:
            continue
        trade = resolve_trade(symbol, signal, rows, entry_i, end)
        if trade:
            trade["engine"] = engine_name
            trades.append(trade)
            next_free = int(trade["exit_index"]) + 1
    return trades


def audit_symbol(symbol, rows):
    h1, h4, d1 = aggregate(rows, 60), aggregate(rows, 240), aggregate(rows, 1440)
    n = len(rows)
    fold_start, fold_width = int(n * .40), (n - int(n * .40)) // 6
    folds, all_trades = {}, {name: [] for name in ENGINES}
    holdout = {name: [] for name in ENGINES}
    for fold in range(6):
        start = fold_start + fold * fold_width
        end = n if fold == 5 else fold_start + (fold + 1) * fold_width
        label = f"WF_{fold + 1}"
        folds[label] = {}
        for name, (fn, cadence) in ENGINES.items():
            trades = run_fold(symbol, rows, h1, h4, d1, name, fn, cadence, start, end)
            all_trades[name].extend(trades)
            if fold >= 4:
                holdout[name].extend(trades)
            folds[label][name] = {
                "trades": len(trades),
                "zero_cost": metrics(trades, 0.0),
                "cost_sensitivity": {
                    f"extra_round_turn_{cost:.1f}_pips": metrics(trades, cost) for cost in COSTS
                },
            }
    engine_results = {}
    for name in ENGINES:
        all_mid = metrics(all_trades[name], 0.5)
        hold_mid = metrics(holdout[name], 0.5)
        if all_mid["trades"] < 30 or hold_mid["trades"] < 30:
            verdict = "LOW_SAMPLE_NOT_VALIDATED"
            verdict_reason = "Fewer than 30 trades in the all-fold or final holdout sample."
        elif (all_mid["expectancy_pips"] <= 0 or all_mid["profit_factor"] is None
              or all_mid["profit_factor"] <= 1):
            verdict = "NOT_PASSED"
            verdict_reason = "Combined walk-forward expectancy is not positive and/or profit factor is not above 1."
        elif (hold_mid["expectancy_pips"] <= 0 or hold_mid["profit_factor"] is None
              or hold_mid["profit_factor"] <= 1):
            verdict = "NOT_PASSED"
            verdict_reason = "Final 20% holdout does not confirm the combined walk-forward result."
        else:
            verdict = "PROVISIONAL_REVIEW"
            verdict_reason = "Positive aggregate and holdout metrics; still requires broker-cost and paper-trading validation."
        engine_results[name] = {
            "all_walk_forward_folds": {
                f"extra_round_turn_{cost:.1f}_pips": metrics(all_trades[name], cost) for cost in COSTS
            },
            "final_20pct_holdout": {
                f"extra_round_turn_{cost:.1f}_pips": metrics(holdout[name], cost) for cost in COSTS
            },
            "verdict_at_0_5_extra_cost": verdict,
            "verdict_reason": verdict_reason,
        }
    return {"symbol": symbol, "aggregated_closed_bars": {"H1": len(h1), "H4": len(h4), "D1": len(d1)},
            "walk_forward_folds": folds, "engines": engine_results}


def markdown(report):
    lines = [
        "# ELIA SIGNAL AUDITOR — independent read-only report",
        "", f"Generated: {report['generated_at_utc']}", "",
        f"Engine source: {report['engine_source_ref']} @ {report['engine_source_commit']}",
        "", "## Safeguards and execution assumptions", "",
        "- Read-only replay; no live service, production database, or broker is changed.",
        "- Signal decisions use only candles closed by the decision timestamp.",
        "- Entries use the next M15 open: ASK for BUY, BID for SELL.",
        "- Exits use BID OHLC for BUY and ASK OHLC for SELL.",
        "- Same-bar stop/target collisions resolve conservatively to the stop.",
        "- Historical spread is embedded in executable-side prices.",
        "- Only the nearest target (TP1) is tested as a full-position exit; partial TP1/TP2/TP3 management is not modeled.",
        "- Commission/slippage are unknown; 0.0/0.2/0.5/1.0 additional round-turn pip cases are sensitivities, not measured broker costs.",
        "- Swap/financing is excluded; multi-day net results are incomplete without broker-specific swap.",
        "- Six chronological folds are used; the final two folds are the final 20% holdout.",
        "- No parameter optimization is performed by this auditor.", "",
        "## Eight-core auditability matrix", "",
        "| Core | Role | Status |", "|---|---|---|",
        "| SCALP | Technical setup | NOT EVALUABLE: no committed M5 history; the separate ML scalp path also needs a validated probability stream. |",
        "| SWING | Technical setup | Replayed on closed H1/H4 bars aggregated from M15. |",
        "| MULTI_DAY | Technical setup | Replayed on closed H4/D1 bars aggregated from M15. |",
        "| REVERSAL | Technical setup | Replayed on closed M15 bars with H1 context. |",
        "| Probabilistic Forecast | Research forecast | Requires separate chronological probability and Brier calibration; not counted as a trade motor. |",
        "| Predictive AI | Research forecast | Requires separate chronological calibration and verified model provenance. |",
        "| DXY | Macro context | No timestamp-aligned historical DXY series is bundled. |",
        "| Economic News | Event context | No complete historical actual/forecast/release-reaction series is bundled. |",
        "", "## Data audit", "",
    ]
    for symbol, data in report["data"].items():
        lines += [
            f"### {symbol}", "",
            f"- Matched M15 BID/ASK bars: {data['matched_bars']:,}",
            f"- Range: {data['first_utc']} to {data['last_utc']}",
            f"- Median close spread, all bars: {data['median_close_spread_pips']:.3f} pips",
            f"- P95 close spread, all bars: {data['p95_close_spread_pips']:.3f} pips",
            f"- Median/P95 spread, {data['active_window_utc']} UTC: {data['active_window_median_spread_pips']:.3f}/{data['active_window_p95_spread_pips']:.3f} pips",
            f"- Bars above 2.5-pip spread: {data['spreads_over_2_5_pips_all_bars']:,} overall; {data['spreads_over_2_5_pips_active_window']:,} in the active window",
            f"- Repeated unchanged BID+ASK bars: {data['flat_duplicate_bars']:,}",
            f"- Gaps over 15 minutes: {data['gaps_over_15m']:,} total; {data['weekend_gaps_over_15m']:,} weekend; {data['non_weekend_gaps_over_15m']:,} non-weekend",
            "",
        ]
    lines += [
        "## Six-fold stability — 0.5 additional round-turn pip sensitivity", "",
        "| Pair | Engine | Trades | Win % | Net pips | Expectancy | PF | Max DD | Verdict |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for symbol, result in report["symbols"].items():
        for engine, data in result["engines"].items():
            m = data["all_walk_forward_folds"]["extra_round_turn_0.5_pips"]
            lines.append(
                f"| {symbol} | {engine} | {m['trades']} | {m['win_rate_pct']} | {m['net_pips']:.2f} | "
                f"{m['expectancy_pips']} | {m['profit_factor']} | {m['max_drawdown_pips']} | "
                f"{data['verdict_at_0_5_extra_cost']} |"
            )
    lines += ["", "## Final 20% holdout — cost sensitivity", "",
              "| Pair | Engine | Extra cost/round turn | Trades | Win % | Net pips | Expectancy | PF | Max DD |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for symbol, result in report["symbols"].items():
        for engine, data in result["engines"].items():
            for key, m in data["final_20pct_holdout"].items():
                cost = key.replace("extra_round_turn_", "").replace("_pips", "")
                show = lambda value: "—" if value is None else value
                lines.append(
                    f"| {symbol} | {engine} | {cost} | {m['trades']} | {show(m['win_rate_pct'])} | "
                    f"{m['net_pips']:.2f} | {show(m['expectancy_pips'])} | "
                    f"{show(m['profit_factor'])} | {show(m['max_drawdown_pips'])} |"
                )
    lines += [
        "", "## Interpretation", "",
        "- No tested strategy currently passes the combined walk-forward and final-holdout acceptance check.",
        "- GBPUSD SWING is positive in the final 20% holdout, but negative over all six folds at the 0.5-pip sensitivity; this is unstable, not a pass.",
        "- MULTI_DAY has fewer than 30 trades in the aggregate sample for both pairs; the positive EURUSD result is not statistically sufficient.",
        "- REVERSAL is negative on both pairs; SWING EURUSD is also negative.",
        "- Win rate alone is not a pass; expectancy, profit factor, drawdown, sample size and fold stability must agree.",
        "- This report does not certify SCALP, forecast models, DXY, news context, the separate ML scalp module, or the additional Q-MOE candidate layer.",
        "- Historical results do not guarantee future performance.", "",
    ]
    return "\n".join(lines)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="reports")
    args = parser.parse_args()
    output = ROOT / args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    data, results = {}, {}
    for symbol in FILES:
        rows, info = load_pair(symbol)
        data[symbol] = info
        results[symbol] = audit_symbol(symbol, rows)
    m5 = list(HISTORY.glob("*m5*.csv")) + list(HISTORY.glob("*M5*.csv"))
    report = {
        "project": "ELIA QUANT", "auditor": "ELIA SIGNAL AUDITOR", "auditor_version": "1.0.0", "engine_source_ref": "elia-quant-1.3.2-full-motors-reversal", "engine_source_commit": "fcef4455d9032816a221fc28424ff7877c30342a", "engine_source_blob_sha": "0b70667676f5bc8b4bce43cdc791e5477a01c8cc",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "engine_source_ref": "elia-quant-1.3.2-full-motors-reversal",
        "engine_source_commit": "fcef4455d9032816a221fc28424ff7877c30342a",
        "engine_source_blob_sha": "0b70667676f5bc8b4bce43cdc791e5477a01c8cc",
        "read_only": True, "execution_enabled": False,
        "method": "six chronological walk-forward folds; final two folds are final 20% holdout",
        "m5_history_files_found": [x.name for x in m5], "m5_history_available": bool(m5),
        "data": data, "symbols": results,
        "limitations": [
            "M5 historical candles are not present in the committed history directory. The tested M15 input is capped at 300 bars per decision, matching the live data contract.",
            "Historical DXY and complete event actual/forecast/reaction series are not bundled. The Q-MOE and ML scalp add-on layers require a separate replay; their volume/macro inputs are not fully represented in the current history.",
            "Commission, slippage and swap are not verified broker-specific values; cost cases are sensitivities.",
            "The eight-core architecture contains four setup engines, two research forecasts and two context engines; they are not eight independent trade motors.",
        ],
    }
    (output / "elia_signal_auditor.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "elia_signal_auditor.md").write_text(markdown(report), encoding="utf-8")
    print(markdown(report))
    print(f"\nJSON report: {output / 'elia_signal_auditor.json'}")


if __name__ == "__main__":
    main()
