# Research Milestone 5 — Context-Keyed Tool Identity and Selection

## Scope dimensions
Every tool identity includes tool ID/version, family, symbol, session, regime,
news-state, timeframe, preregistered hypothesis and source provenance. Results
from another family, session, news state or timeframe cannot be pooled into
this comparison.

## Selection behavior
- Requires closed, OOS, preregistered outcomes with explicit provenance.
- Compares net returns in the exact requested context.
- Minimum sample and conservative challenger-vs-incumbent CI are configurable.
- Reports tool versions and hypothesis IDs.
- The result is a research recommendation only. Automatic switching, signal
  delivery, trade execution and production promotion remain disabled.
- A DURING_NEWS specialist's results are kept separate from normal sessions;
  PRE_NEWS, POST_NEWS, session and timeframe scope are explicit registry keys.

## Research limitations
Normal confidence intervals do not account for serial dependence, nonstationarity,
or the full repeated-search burden. A complete invention campaign must retain
all preregistered hypotheses and apply multiple-testing correction to the real
vector of p-values, followed by untouched holdout and cost-aware validation.
