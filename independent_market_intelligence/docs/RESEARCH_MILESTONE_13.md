# Research Milestone 13 — Strict Walk-Forward Evaluation

## Implemented

- Replaced string-based timestamp comparisons with strict ISO-8601 parsing.
  Every row must carry an explicit timezone; comparisons are normalized to UTC.
- Enforced the ordered split sequence TRAIN, VALIDATION, OOS, HOLDOUT.
  Overlap, reversal, and timestamp reuse across splits fail closed.
- Added a configurable temporal embargo between adjacent split windows.
- Kept evaluation isolated to one family, symbol, session, and regime per run.
  Mixed contexts and duplicate outcome identities are rejected.
- Expanded per-split metrics with win/loss counts, net expectancy, total net
  return, profit factor, peak-to-trough drawdown, Brier score, and calibration
  error. Return metrics use the supplied net returns in basis points.
- Reports split windows and explicit safety flags. The evaluator never enables
  production promotion, signal delivery, or trade execution.

## Important interpretation limits

- This evaluator does not create labels or market prices and does not authenticate
  upstream fills, spreads, commissions, slippage, swaps, or source timestamps.
  The supplied `net_return_bps` must already be computed from an auditable,
  realistic execution-cost model. A separate replay/cost audit remains required.
- Profit factor and drawdown here are descriptive metrics over the supplied
  outcome sequence; they do not replace block-bootstrap confidence intervals,
  tail-risk analysis, or portfolio-level exposure analysis.
- A single family/context is evaluated at a time. Aggregating results across
  families or market contexts requires a separately preregistered aggregation
  protocol.
- The holdout is only meaningfully untouched if selection, feature design,
  threshold tuning, and model choice were frozen before it was opened.
- Multiple-testing correction remains a separate gate over the complete
  preregistered hypothesis family. BH-FDR assumptions must be justified.

## Tests

- Existing family/context isolation and duplicate-identity checks.
- Timezone-naive timestamps rejected.
- Chronological reversal and insufficient embargo rejected.
- Per-split net expectancy, profit factor, and drawdown calculations.
- Explicit checks that operational promotion and execution remain disabled.

## Status

Research implementation only. Passing these software checks is not evidence
that any invention has predictive skill or is ready for operational use.
