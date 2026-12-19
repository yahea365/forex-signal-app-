# Research Milestone 20 — Computed Independent Holdout Gate

## Implemented

- The evaluator no longer accepts `independent_holdout=true` as proof.
- Requires a second, separately supplied paired candidate/baseline return series
  in `holdout_paired_outcomes`.
- Computes holdout net edge and uncertainty independently with the paired
  moving-block bootstrap.
- Requires the holdout window to begin strictly after the OOS baseline window
  ends. Both windows are normalized to UTC before comparison.
- Requires an explicit preregistration attestation
  `holdout_preregistered_before_opening=true`.
- Requires a positive lower confidence bound for candidate-minus-baseline net
  edge on the holdout.
- Adds holdout edge, confidence bounds, and empirical p-value to the evaluation
  metrics. Missing, overlapping, reversed, under-sized, non-finite, or
  non-positive holdout evidence fails closed.

## Required separation

- `baseline_paired_outcomes` is the development/OOS comparison series used
  for candidate inference and the candidate p-value in the preregistered
  multiple-testing family.
- `holdout_paired_outcomes` is a later confirmatory sample and must not be used
  to tune features, thresholds, model selection, or the OOS p-value.
- The holdout must be frozen and preregistered before it is opened. The code
  checks the explicit attestation and temporal separation, but cannot prove
  that a human or upstream process did not inspect the holdout early.

## Status

Research-only. This is a stricter confirmation gate, not production approval.
A positive historical holdout does not guarantee future profitability.
