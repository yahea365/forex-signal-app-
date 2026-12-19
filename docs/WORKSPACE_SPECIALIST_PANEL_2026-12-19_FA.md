# Autonomous Research Specialist Panel — 2026-12-19

## Six specialist roles
1. Data Steward — source lineage, missingness, timestamp alignment and outcome labels.
2. Quant Statistician — sample sufficiency, confidence intervals, calibration, baselines and multiple testing.
3. Microstructure Researcher — price-formation hypotheses, price-derived event clusters, wave pressure and exhaustion proxies; no claim to consolidated OTC order flow.
4. Signal Engineer — independent feature ablations and horizon fit for SCALP, SWING, MULTI_DAY and FUTURE_TURNING_POINT.
5. Risk & Execution Reviewer — realistic spread, commission, slippage, swap, drawdown and fill assumptions.
6. Adversarial Auditor — leakage, overfit, regime fragility, unsupported claims and holdout integrity.

## Implementation
- `workspace_agent/specialist_panel.py` executes six deterministic software specialist reviews concurrently with a bounded thread pool.
- Specialists receive the same audit snapshot and return structured findings/actions for each family.
- A conservative synthesis prioritizes data/label repair before model changes, then cost/holdout gates, then feature ablation.
- The panel is integrated into the 22:30 Europe/Berlin nightly audit's autonomous evolution report and stored as a research engine result.
- Tests verify all six roles, all four family summaries, evidence-first priority, and no holdout/live strategy access.

## Honest scope
This is a parallelized, reproducible specialist software panel. It is not six autonomous external LLM agents and does not use a supercomputer. Current GitHub CI runner is a hosted Ubuntu runner with bounded compute; it is not HPC. The architecture may later route roles to independent model services, but that requires actual credentials, deployment, cost and privacy controls and must be recorded explicitly.

## Method replacement
The director can automatically select a candidate for isolated Shadow only when an independently populated candidate registry passes all hard gates in `workspace_agent/research_director.py`. The current runner passes an empty registry, so it deliberately returns `NO_VALIDATED_METHOD`; it does not yet auto-replace a family method in live or even Shadow routing. This avoids turning a proposed or merely tested feature into a selected strategy. The next implementation step is evidence-backed candidate registry ingestion and Shadow canary persistence, followed by automatic rollback on failed validation.

## Gates remain
Source quality, temporal integrity, feature ablation, chronological walk-forward, untouched holdout, multiple-testing correction, complete trading costs, uncertainty/calibration and adequate sample/regime coverage. A successful CI run is code verification, not a market-edge result.
