# Research Milestone 29 — Recomputed Performance and Opportunity Coverage

## Implemented
- Added a deterministic metrics engine over itemized, closed, cost-reconciled
  candidate trade outcomes and a separate eligible-opportunity ledger.
- Win rate is computed from the fraction of closed candidate net outcomes above zero.
- Profit Factor is computed from the sum of positive net returns divided by the
  absolute sum of negative net returns. If the sample has no losses, PF is marked
  undefined and cannot pass the minimum-PF acceptance threshold.
- Drawdown is computed chronologically from compounded net returns and the
  running equity peak.
- Coverage is computed as accepted candidate signals divided by all eligible
  opportunities, not merely the number of trades in the result sample.
- Every accepted opportunity must map to exactly one candidate trade ID and
  matching timestamp in the cost ledger. Every candidate trade must map back to
  one accepted eligible opportunity.
- Opportunity records require exact family/symbol/session/regime scope and
  independent source IDs. Cross-scope rows, duplicate IDs, unlinked trades,
  rejected opportunities carrying trade IDs, and missing coverage evidence fail.
- The invention evaluator adds a content-evidenced `outcome_metrics_reconciled`
  gate. Both OOS and independent holdout ledgers must produce valid metrics.
- Caller-supplied metrics, when present, are reconciled against computed values;
  the evaluator then reports the recomputed values rather than trusting caller
  declarations. Missing or mismatched ledgers prevent scientific candidacy.

## Boundaries
This is a ledger and arithmetic contract. It does not authenticate broker fills,
prove that all eligible opportunities were captured, or guarantee that the
upstream fill model reproduces real execution. A trustworthy deployment still
requires immutable fill receipts, source authentication, correct instrument
contract/pip conversion, and complete eligible-opportunity capture.

## Next
1. Bind costed outcomes and opportunity rows to immutable fill IDs and raw source
   receipts.
2. Add instrument-specific pip/contract conversion and broker commission/spread/
   financing schedules.
3. Recalculate metrics independently for each family × session × event state ×
   regime, with minimum sample and uncertainty requirements.
4. Bind the adaptive invention requests to preregistered invention runs and the
   existing independent evaluator, preserving event-state scope.
