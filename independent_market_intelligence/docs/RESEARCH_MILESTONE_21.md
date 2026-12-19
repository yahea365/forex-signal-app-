# Research Milestone 21 — Reconcile Declared OOS Metrics with Paired Evidence

## Implemented

- The evaluator now requires the declared OOS sample size to equal the number
  of timestamped paired candidate/baseline observations.
- The declared candidate net expectancy must match the candidate's arithmetic
  mean net return computed from those paired observations (tolerance 1e-8 bps).
- A mismatch adds explicit failure reason codes and closes the baseline gate.
- The paired return series is therefore the source of truth for OOS sample
  count and candidate mean net expectancy; caller-supplied summary metadata
  cannot silently override it.

## Scope and limitations

- This consistency check does not independently verify the upstream trade
  ledger, fill prices, spread, commissions, slippage, financing, or whether the
  baseline and candidate were exposed to identical opportunities.
- Profit factor, drawdown, win rate, and coverage still require a separately
  validated trade/opportunity ledger before they can be considered audited.
- A matching number is not proof that the upstream metric calculation is valid.
- All acceptance remains research-only; no production promotion is enabled.
