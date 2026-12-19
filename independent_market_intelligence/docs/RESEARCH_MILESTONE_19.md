# Research Milestone 19 — Degenerate Bootstrap Rejection

## Implemented

- Paired moving-block bootstrap now rejects a zero-variance paired-difference
  series instead of reporting a degenerate confidence interval and a misleading
  finite-sample empirical p-value.
- Evaluation fixtures use variable paired returns so the tests exercise a
  non-degenerate sampling distribution.
- Added explicit regression coverage for constant paired differences.

## Interpretation

A constant observed candidate-minus-baseline return series contains no
empirical variation from which to estimate sampling uncertainty. Returning a
zero-width confidence interval would overstate what the data support. The
evaluator now fails closed with `ZERO_VARIANCE_PAIRED_DIFFERENCES`.

This check is not a substitute for stationarity diagnostics, block-length
sensitivity, or a more complete dependence model.
