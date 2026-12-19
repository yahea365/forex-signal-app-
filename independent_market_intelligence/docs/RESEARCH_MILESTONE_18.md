# Research Milestone 18 — Candidate P-Value Lineage

## Additional hardening

- The candidate's p-value in the complete preregistered hypothesis family must
  match the empirical two-sided p-value computed from its paired net-return
  moving-block bootstrap (tolerance: 1e-9).
- The evaluator rejects a missing paired test, missing family, invalid candidate
  index, or mismatch between registered and computed candidate p-values.
- Holm correction is then applied to the full family, including the candidate's
  computed paired-net-edge p-value.
- This prevents a caller from supplying a favorable unrelated p-value for the
  candidate while separately supplying a paired baseline report.

## Required discipline

The preregistration must identify the exact candidate hypothesis, baseline,
paired return series, bootstrap block length, resampling count, confidence
level, and family membership before the holdout is opened. The full family must
include all actually explored variants. Any changes after observing holdout
results invalidate that holdout for confirmatory inference.

The bootstrap p-value remains approximate and depends on the resampling
assumptions. This is a research gate, not a production approval.
