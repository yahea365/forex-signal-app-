# Research Milestone 11 — Source-Derived Temporal Evidence

## Scope

This milestone improves the independent research Shadow pipeline only. It does not connect to ELIA QUANT or ELIA98, does not alter production services, and does not enable signal delivery, automatic execution, or promotion.

## Implemented

- The central shadow adapter preserves explicit `source_observations` (or `evidence_records`) supplied by a candidate record.
- Each observation is preserved as source data; the adapter does not manufacture an observation timestamp from candidate event time, snapshot time, candle close, ingestion time, or wall-clock time.
- The central shadow ingest persists these source observations in the event payload for later audit.
- `build_temporal_evidence_manifest(snapshot_time, source_observations)` constructs a manifest from the explicit values only.
- The invention orchestrator automatically attaches that manifest when an evidence bundle supplies both `snapshot_time` and `source_observations`, and no explicit manifest was supplied.
- The existing temporal auditor remains the final fail-closed gate: timezone-aware snapshot and observation times, unique evidence IDs, non-empty source IDs, and no observation after the snapshot are required.

## Input contract

A source observation must explicitly provide:

```json
{
  "evidence_id": "bars-20261219-001",
  "source_id": "vendor-bars-v1",
  "observed_at": "2026-12-19T09:59:30Z"
}
```

The enclosing evidence bundle must provide its own timezone-aware `snapshot_time`. Missing or malformed values are retained as incomplete evidence and cause the temporal gate to fail; no fallback timestamp is inferred.

## Scientific limitation

This check verifies structural provenance and temporal ordering of timestamps supplied to the system. It cannot independently authenticate a vendor's clock, prove when a provider actually made data available, or establish that a source record was not backfilled or altered. Those require independently captured immutable source receipts, provider/API audit metadata, and controlled collection infrastructure. A passing temporal audit is therefore necessary but not sufficient evidence of data authenticity.

## Verification

GitHub Actions run 79 completed successfully on the research branch:
- 70 tests passed.
- `python -m compileall -q app tests` passed.

All inventions remain research hypotheses or validation candidates. CI success is software verification, not proof of predictive edge or profitability.
