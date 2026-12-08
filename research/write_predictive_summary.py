"""Write the GitHub Actions Markdown summary for an ELIA ML report."""
import json
import os
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "elia_predictive_ml_v1_report.json"
report = json.load(open(path, encoding="utf-8"))
target = os.environ.get("GITHUB_STEP_SUMMARY")
if not target:
    raise SystemExit("GITHUB_STEP_SUMMARY is not set")
with open(target, "a", encoding="utf-8") as out:
    out.write("# ELIA Predictive ML V1 — walk-forward results\n\n")
    out.write("**Research only. Raw classifier scores are not calibrated probabilities; no live signals or orders.**\n\n")
    for pair, data in report["pairs"].items():
        out.write(f"## {pair} — {data['aligned_bars']:,} aligned M15 bars\n\n")
        out.write("| Horizon | Model | Accuracy | Balanced accuracy | Macro F1 | Brier | Trades | Win rate | Net pips |\n")
        out.write("|---|---|---:|---:|---:|---:|---:|---:|---:|\n")
        for horizon, result in data["horizons"].items():
            for model, metrics in result["metrics"].items():
                win_rate = "-" if metrics["win_rate"] is None else f"{metrics['win_rate']:.1%}"
                out.write(
                    f"| {horizon} | {model} | {metrics['accuracy']:.3f} | "
                    f"{metrics['balanced_accuracy']:.3f} | {metrics['macro_f1']:.3f} | "
                    f"{metrics['multiclass_brier']:.3f} | {metrics['trades']} | "
                    f"{win_rate} | {metrics['net_pips']:.1f} |\n"
                )
        out.write("\n")
