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

## Important boundary
This milestone provides the reusable reconciliation engine. It does not yet
replace every legacy net-return input in the invention evaluator. The next
integration step must make this ledger mandatory for both OOS and independent
holdout pairs, reconcile every paired net return to it, and reject boolean-only
claims such as `net_of_all_costs=true`.

## Next
1. Require itemized candidate/baseline ledgers for OOS and later holdout windows.
2. Bind every ledger row to immutable fill IDs and raw broker/execution receipts.
3. Recompute expectancy, profit factor, drawdown, win rate, and coverage from a
   closed opportunity/trade ledger rather than caller-supplied metrics.
4. Only then allow the existing independent evaluator to consider approval.
