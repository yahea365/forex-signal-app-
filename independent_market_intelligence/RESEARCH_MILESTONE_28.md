# Research Milestone 28 — Itemized Transaction-Cost Reconciliation

## Implemented
- Added a cost ledger for paired candidate and baseline closed outcomes.
- Each leg requires gross return, spread, commission, slippage, financing,
  trade ID, timestamp, cost-model ID/version, source IDs, and a closed flag.
- Net return is recomputed as gross minus spread, commission, slippage, and
  financing. Financing may be negative to represent a credit; other cost
  components cannot be negative.
- Candidate and baseline legs must refer to the same paired opportunity timestamp.
  Duplicate pair IDs, duplicate timestamps, open trades, missing sources,
  timezone-naive timestamps, and non-finite values are rejected.
- Optional declared net values are checked against recomputed net values.
- The normalized ledger receives a deterministic SHA-256 digest.
- The audit explicitly does not claim that source records or broker fills are
  authentic; it verifies supplied evidence structure and arithmetic only.

## Evaluator integration
- The independent invention evaluator now requires itemized ledgers for both
  baseline OOS pairs and the later independent holdout pairs.
- Every caller-declared candidate/baseline net return must match the ledger's
  recomputed net return within a strict numeric tolerance.
- A boolean such as `net_of_all_costs=true` is no longer sufficient. Missing,
  malformed, or mismatched OOS/holdout cost ledgers close the
  `economic_net_costs` acceptance gate.
- Statistical diagnostics still run on supplied paired outcomes when the cost
  ledger is missing, so baseline and multiplicity failure reasons remain visible;
  however, such a result cannot pass the economic-cost gate.
- Persisted evaluation fixtures now include separate itemized OOS and holdout
  ledgers with their own trade IDs and provenance.

## Next
1. Bind every ledger row to immutable fill IDs and raw broker/execution receipts.
2. Recompute expectancy, profit factor, drawdown, win rate, and coverage from a
   closed opportunity/trade ledger rather than caller-supplied metrics.
3. Add source-authenticated spread/commission schedules and financing/swap
   accruals with instrument-specific pip/contract conversion.
4. Only then allow the existing independent evaluator to consider approval.
