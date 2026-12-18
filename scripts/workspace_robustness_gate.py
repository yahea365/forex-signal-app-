#!/usr/bin/env python3
"""Independent robustness gate for exploratory four-family sweep; never deploys signals."""
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "research-artifacts" / "indicator_sweep_report.json"
OUT = ROOT / "research-artifacts" / "robustness_gate_report.json"

def evaluate(report):
    rows = report.get("strategies", [])
    groups = defaultdict(list)
    for row in rows:
        key = (row.get("symbol"), row.get("family"), row.get("strategy"), row.get("param_id"))
        groups[key].append(row)
    scored = []
    for key, scenarios in groups.items():
        fold_values = [f.get("expectancy_pips") for s in scenarios for f in s.get("folds", [])]
        fold_trades = [f.get("trades", 0) for s in scenarios for f in s.get("folds", [])]
        all_costs_positive = bool(fold_values) and all(v is not None and v > 0 for v in fold_values)
        enough_samples = sum(s.get("trades", 0) for s in scenarios) >= 100 and all(t >= 5 for t in fold_trades)
        passed = all_costs_positive and enough_samples
        scored.append({
            "symbol": key[0], "family": key[1], "strategy": key[2], "param_id": key[3],
            "cost_scenarios": len(scenarios), "folds_checked": len(fold_values),
            "total_trades_across_cost_runs": sum(s.get("trades", 0) for s in scenarios),
            "min_fold_expectancy_all_costs": min((v for v in fold_values if v is not None), default=None),
            "all_costs_all_folds_positive": all_costs_positive,
            "sample_gate_pass": enough_samples,
            "robustness_gate_pass": passed,
            "decision": "RESEARCH_CANDIDATE_ONLY" if passed else "NO_GO_NOT_ROBUST",
        })
    return {
        "research_only": True, "execution_enabled": False,
        "purpose": "Reject fragile winners; do not treat positive backtest as proven edge.",
        "input_strategy_rows": len(rows), "candidate_groups": len(scored),
        "robust_candidates": sum(x["robustness_gate_pass"] for x in scored),
        "gate": "all tested cost scenarios and every walk-forward fold positive; >=100 trades aggregated across cost runs; >=5 trades per fold",
        "holdout_used": False,
        "warning": "Passing this preliminary gate does not imply statistical significance, out-of-sample validation, broker realism, or permission to activate.",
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
