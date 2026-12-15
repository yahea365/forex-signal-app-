# ELIA98 Operational Research Continuation — AUDIT-167 to AUDIT-170
Date: 2026-12-14
Branch: `feature/elia98-isolated-module-20261213`
Status: CODE AND TESTS COMMITTED; CI EXECUTION PENDING AT DOCUMENT CREATION.

## AUDIT-167 — Entry selection must follow availability time
Code review found a look-ahead risk in the initial entry selector: choosing the minimum provider event timestamp can select a quote that arrived later than another quote and was not yet available to the strategy.

Correction in `app/quant_lab/elia98/label_contracts.py`:
- Candidate quote event time must be strictly after decision time.
- Candidate availability time must be strictly after decision availability time.
- Entry wait is bounded by availability time, not only provider event time.
- Quote age at availability is bounded by an explicit `max_quote_age_ms` experiment parameter.
- Selection order is earliest availability timestamp, then event timestamp and stable quote ID.
- No valid candidate returns `NO_ENTRY`; there is no same-time close fallback.

This is a point-in-time selection rule, not proof of actual broker fill. The execution/fill model remains separate and must account for latency, executable liquidity and slippage.

## AUDIT-168 — Point-in-time dataset manifest primitive
Added `app/quant_lab/elia98/dataset_manifest.py`:
- source record ID and logical record ID;
- record kind and instrument;
- provider event timestamp and system availability timestamp;
- source name and vintage ID;
- SHA-256 of the exact source payload;
- decision timestamp, asset, horizon, policy, adapter and feature versions.

The validator rejects late-available information, future market observations, invalid payload hashes, unsupported DXY/news scope, duplicate record IDs and multiple vintages for the same logical record in one manifest.

Future scheduled news events are allowed only when their record was already available by the decision timestamp. This distinguishes event time from information availability time.

## AUDIT-169 — Canonical snapshot identity
`DatasetManifest.canonical_id()` hashes sorted, versioned source references and payload hashes. Record ordering does not alter identity. Retrieval time is deliberately excluded. Any changed payload, vintage, policy, adapter, feature version, decision timestamp or included source record changes the canonical identity.

This primitive is not yet connected to the BiQuote/Dukascopy/news ingestion path. Provider history acquisition, point-in-time vintage storage, adapter integration and reproducible real-data manifests remain open work.

## AUDIT-170 — Automated validation wiring
Updated `.github/workflows/elia98-module-ci.yml` to include:
- `tests/test_elia98_label_contracts.py`
- `tests/test_elia98_dataset_manifest.py`

The isolated-module test step now runs both suites with the existing ELIA98 isolation tests. Push and pull-request path filters include both test files.

At the time this document was written, the relevant GitHub Actions runs were still installing dependencies; no pass/fail result is claimed here.

## Files added or changed
- Added `app/quant_lab/elia98/dataset_manifest.py`
- Added `tests/test_elia98_dataset_manifest.py`
- Updated `app/quant_lab/elia98/label_contracts.py`
- Updated `tests/test_elia98_label_contracts.py`
- Updated `.github/workflows/elia98-module-ci.yml`

## Gate status
- AUDIT-167: IMPLEMENTED; test execution pending.
- AUDIT-168: IMPLEMENTED as a validation primitive; provider ingestion integration NOT IMPLEMENTED.
- AUDIT-169: IMPLEMENTED as deterministic identity primitive; replay reproducibility NOT EXECUTED on real data.
- AUDIT-170: CI wiring IMPLEMENTED; CI result PENDING.
- Real historical dataset: NOT ACQUIRED/VERIFIED in this work.
- Walk-forward, purge/embargo, CPCV experiments: NOT EXECUTED.
- Statistical/economic/OOS acceptance: NOT ACCEPTED.
- ELIA QUANT core and Railway production: UNCHANGED; no deployment performed.

## Next operational sequence
1. Confirm CI result on the final branch head and fix any software failures.
2. Connect manifest construction to the isolated ELIA98 data adapters without altering ELIA QUANT data/signal paths.
3. Persist point-in-time provider vintages for EURUSD, GBPUSD, DXY and news, with explicit missing-data reason codes.
4. Replay historical bid/ask quote sequences and verify the entry/exit event ordering against the declared availability/latency model.
5. Only then implement sample labeling and walk-forward/purged evaluation over real data.
