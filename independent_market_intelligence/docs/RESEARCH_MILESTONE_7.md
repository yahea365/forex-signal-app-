# Research Milestone 7 — Paired OOS Tool Comparison

## Why this change
A previous context selector compared two independent samples with a normal
confidence interval. Different tools could have been evaluated on different
market opportunities, and multiple versions/hypotheses could be pooled under
one tool ID. Those conditions can bias a research ranking.

## Implemented
- Each outcome now requires a stable `market_case_id` for the same opportunity/
  snapshot under which candidate tools are compared.
- Challenger-vs-incumbent estimates use only the intersection of exact market
  case IDs and paired net-return differences.
- Tool summaries fail closed if they mix version, hypothesis, or preregistration
  identities, or contain duplicate market-case IDs.
- Reports disclose paired sample count, eligibility, and exclusion reason.
- Existing context isolation (family/symbol/session/regime/news-state/timeframe)
  and shadow-only behavior remain.

## Tests added
- Paired evaluation on shared market cases.
- Unmatched high-return observations cannot inflate paired edge.
- Mixed versions block selection.
- Missing market-case identity fails validation.

## Limitations
- This is a conservative research screening estimate, not proof of alpha.
- Normal paired CI still does not model serial dependence; block bootstrap,
  multiple-testing correction across the full invention family, and untouched
  holdout evaluation remain required.
- No automatic tool switch, signal delivery, trading, or production promotion.
- Actual live market feed and full research data provenance are not connected.
