# Research Milestone 16 — Paired Baseline and Block Bootstrap Gate

## Implemented

- Added paired comparison of invention and incumbent-baseline net returns.
- Requires explicit, timezone-aware, unique timestamps and finite net returns
  for both candidate and baseline.
- Computes candidate-minus-baseline mean net edge in basis points.
- Uses a moving-block bootstrap over paired differences to preserve local
  serial dependence approximately.
- Reports percentile confidence interval, empirical two-sided p-value,
  block length, sample count, seed, and whether the lower confidence bound
  is above zero.
- Wired this calculation into InventionEvaluator. A caller-provided
  `baseline_comparison=true` is no longer sufficient: the evaluator requires
  paired outcomes and computes the baseline gate itself.
- Missing, invalid, undersized, or non-positive-edge baseline evidence fails
  closed. Baseline metrics are appended to the evaluation record.

## Required input contract

`baseline_paired_outcomes` is a list of rows containing:
- `timestamp`: explicit ISO-8601 timestamp with timezone;
- `candidate_net_bps`: candidate's realized return after all applicable costs;
- `baseline_net_bps`: baseline's realized return after the same cost convention.

`baseline_bootstrap` optionally supplies `block_length`, `bootstrap_samples`,
`confidence_level`, and `seed`. Defaults are block length 5, 1200 replicates,
95% confidence, and a fixed reproducibility seed. The minimum paired sample
defaults to the evaluator's minimum OOS sample size.

## Interpretation and limitations

- Candidate and baseline must be evaluated on the same opportunities, time
  window, execution assumptions, and cost convention. Pairing is invalid if
  the two series are not genuinely aligned.
- The moving-block bootstrap is approximate. Block length must be preregistered
  and sensitivity-tested; stationarity within the evaluated window is an
  assumption, not a fact guaranteed by the code.
- The empirical bootstrap p-value is diagnostic and must still be included in
  the complete preregistered multiple-testing family.
- A positive lower confidence bound is a conservative research gate, not a
  guarantee of future performance.
- The module cannot authenticate upstream fills, market data, or cost inputs.

## Status

Research-only. This milestone does not promote inventions, enable signals, or
enable trade execution. A passing software test does not constitute a passed
scientific experiment.
