# Research Milestone 15 — Dependence-Robust Multiple-Testing Gate

## Implemented

- Retained Benjamini-Hochberg FDR as an explicit option, with its dependence
  caveat stated in the API result.
- Added Holm-Bonferroni step-down adjusted p-values and decisions.
- The invention promotion research gate now defaults to Holm-Bonferroni because
  the research pool contains related inventions and correlated hypotheses.
- The gate requires the complete preregistered p-value vector; a single
  candidate p-value or guessed family size is rejected.
- Unknown correction methods fail closed.
- The gate still cannot authorize production promotion, signal delivery, or
  trade execution.

## Statistical interpretation

- Holm-Bonferroni controls family-wise error under arbitrary dependence when
  the supplied p-values are valid for their preregistered tests.
- Benjamini-Hochberg controls FDR under independence or suitable positive
  dependence; do not assume those conditions without evidence.
- Neither correction repairs data leakage, invalid labels, misspecified tests,
  optional stopping, unregistered hypotheses, or an already-contaminated holdout.
- The hypothesis family must include all candidates that were actually explored,
  not merely the candidates selected for the final report.

## Tests

- Holm adjusted p-values and ordering.
- Default use of Holm in the invention gate.
- BH compatibility and full-family enforcement.
- Unsupported correction method rejection.

All results remain research-only; statistical significance is not a guarantee
of economic value or future trading performance.
