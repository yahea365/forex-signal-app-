# Research milestone 2 — status and remaining integration

Branch: research/independent-invention-cycle-v1

## Implemented in code on this branch

- Three distinct evidence-backed need detectors: scientific gap, OOS performance gap, and unmodeled market behavior.
- Multi-discipline invention composer for indicator + method + science/model/transformation combinations, with component/version provenance and bounded combinatorial search.
- Invention evaluator with math/statistics/OOS/leakage/temporal/economic-cost/baseline/reproducibility gates, multiple-testing correction, and independent holdout.
- Shadow outcome ledger accepts closed OOS outcomes only, deduplicates IDs, retains source/preregistration IDs, and computes net return after spread, commission, slippage, and swap.
- Opportunity audit reports seen/accepted/rejected/missed/weak accepted counts by family and rejection reasons, plus later closed OOS outcomes for missed/weak opportunities. It is diagnostic and does not suppress candidates.
- Adaptive tool comparison is isolated by family/symbol/session/regime, requires minimum sample for incumbent and challenger, compares net outcomes, and uses a conservative normal confidence lower bound. It only recommends; it never auto-switches.
- Central arbiter qualification audit is fail-closed on output provenance, time alignment, leakage, cost model, family-specific OOS, calibration, tail risk, holdout, multiple testing, and human review. It can never authorize live signal delivery or execution.
- Dedicated branch CI runs pytest and compileall.

## Still not integrated / not proven

- A production-grade persistent database/event stream ingesting actual Shadow candidate snapshots and lifecycle events is not yet wired to this ledger.
- No live market-data/news/liquidity provider has been authenticated or connected by this milestone; test fixtures are not real market evidence.
- Missed-opportunity counterfactuals need a fixed horizon, executable entry/exit assumptions, bid/ask path, cost model, and ambiguity rules before they are trustworthy.
- The adaptive comparison needs block bootstrap or dependence-robust inference, correction across many challengers, walk-forward replay, and untouched holdout before research approval.
- The central arbiter audit is a qualification checklist, not evidence that the actual central brain has passed it.
- Signal production, delivery, broker connection, auto-switching, and trade execution remain disabled.
- No merge or deploy was performed.

## CI

Workflow: .github/workflows/independent-market-intelligence-ci.yml
The latest GitHub Actions run is queued at report time. Do not mark this milestone test-passed until the run completes successfully.
