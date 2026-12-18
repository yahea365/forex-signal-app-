#!/usr/bin/env python3
"""Conservative cross-cost, cross-fold research gate. Research-only; never enables trading."""
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "research-artifacts" / "indicator_sweep_report.json"
OUT = ROOT / "research-artifacts" / "robustness_gate_report.json"
EXPECTED_COSTS = {"optimistic_sensitivity", "moderate_sensitivity", "stress_sensitivity"}
EXPECTED_FOLDS = 3
MIN_TRADES_PER_FOLD = 5
MIN_TRADES_PER_COST_RUN = 100

def cost_name(row):
    """Accept the actual sweep schema (string) and legacy nested schema; reject other shapes."""
    value = row.get("cost")
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and isinstance(value.get("name"), str):
        return value["name"]
    return None

def evaluate(report):
    rows = report.get("strategies", [])
    groups = defaultdict(list)
    for row in rows:
        key = (row.get("symbol"), row.get("family"), row.get("timeframe"), row.get("strategy"), row.get("param_id"))
        groups[key].append(row)
    scored = []
    for key, scenarios in groups.items():
        by_cost = defaultdict(list)
        for scenario in scenarios:
            by_cost[cost_name(scenario)].append(scenario)
        duplicate_costs = sorted(str(cost) for cost, entries in by_cost.items() if len(entries) != 1)
        missing_costs = sorted(EXPECTED_COSTS - set(by_cost))
        unknown_costs = sorted(str(cost) for cost in set(by_cost) - EXPECTED_COSTS)
        cost_results = []
        all_fold_values, all_fold_trades = [], []
        all_cost_folds_positive = True
        all_sample_gates = True
        shape_ok = not duplicate_costs and not missing_costs and not unknown_costs
        for cost in sorted(EXPECTED_COSTS):
            entries = by_cost.get(cost, [])
            if len(entries) != 1:
                cost_results.append({"cost": cost, "present": False, "folds": [], "trades": 0,
                                    "positive_every_fold": False, "sample_gate_pass": False})
                all_cost_folds_positive = False
                all_sample_gates = False
                continue
            row = entries[0]
            folds = row.get("folds", [])
            valid_shape = len(folds) == EXPECTED_FOLDS
            vals = [f.get("expectancy_pips") for f in folds]
            counts = [f.get("trades", 0) for f in folds]
            positive = valid_shape and all(isinstance(v, (int, float)) and v > 0 for v in vals)
            sample_pass = valid_shape and all(isinstance(t, int) and t >= MIN_TRADES_PER_FOLD for t in counts) and sum(counts) >= MIN_TRADES_PER_COST_RUN
            all_cost_folds_positive &= positive
            all_sample_gates &= sample_pass
            all_fold_values.extend(v for v in vals if isinstance(v, (int, float)))
            all_fold_trades.extend(counts)
            cost_results.append({"cost": cost, "present": True, "fold_count": len(folds),
                                 "trades": sum(counts), "fold_expectancies": vals,
                                 "fold_trade_counts": counts, "positive_every_fold": positive,
                                 "sample_gate_pass": sample_pass})
        passed = shape_ok and all_cost_folds_positive and all_sample_gates
        scored.append({
            "symbol": key[0], "family": key[1], "timeframe": key[2], "strategy": key[3], "param_id": key[4],
            "expected_cost_scenarios": len(EXPECTED_COSTS), "observed_cost_scenarios": len(by_cost),
            "missing_cost_scenarios": missing_costs, "unknown_cost_scenarios": unknown_costs,
            "duplicate_cost_scenarios": duplicate_costs,
            "folds_checked": len(all_fold_values),
            "min_fold_expectancy_all_costs": min(all_fold_values, default=None),
            "min_fold_trades": min(all_fold_trades, default=None),
            "all_costs_all_folds_positive": all_cost_folds_positive,
            "each_cost_run_sample_gate_pass": all_sample_gates,
            "robustness_gate_pass": passed,
            "decision": "RESEARCH_CANDIDATE_ONLY" if passed else "NO_GO_NOT_ROBUST",
            "cost_results": cost_results,
        })
    return {
        "research_only": True, "execution_enabled": False,
        "purpose": "Conservative per-cost, per-fold screening; no strategy is automatically approved.",
        "input_strategy_rows": len(rows), "candidate_groups": len(scored),
        "robust_candidates": sum(x["robustness_gate_pass"] for x in scored),
        "gate": {"required_cost_scenarios": sorted(EXPECTED_COSTS), "folds_per_cost": EXPECTED_FOLDS,
                 "positive_net_expectancy_each_fold_each_cost": True,
                 "min_trades_per_fold_each_cost": MIN_TRADES_PER_FOLD,
                 "min_trades_per_cost_run": MIN_TRADES_PER_COST_RUN,
                 "important": "Trade counts are not pooled across cost scenarios because the same market observations/trades are rerun and are not independent samples."},
        "holdout_used": False,
        "warning": "Preliminary research gate only. No statistical significance, untouched holdout, broker realism, or deployment approval is implied.",
        "results": sorted(scored, key=lambda x: (x["robustness_gate_pass"], x["min_fold_expectancy_all_costs"] or -1), reverse=True),
    }

def main():
    report = json.loads(SOURCE.read_text(encoding="utf-8"))
    result = evaluate(report)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("input_strategy_rows", "candidate_groups", "robust_candidates", "holdout_used")}, indent=2))

if __name__ == "__main__":
    main()
