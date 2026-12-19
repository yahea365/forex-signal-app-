# Research milestone 3 — persistent Shadow, replay, and OOS evaluation

This work remains on research/independent-invention-cycle-v1. No merge or deploy.

## Added

- SQLite event persistence for candidate lifecycle with family/symbol/session/regime/snapshot/candidate/time/provenance.
- SQLite closed OOS outcome ledger with unique outcome IDs and net costs (spread, commission, slippage, swap); can reconstruct in-memory stratified ledger.
- Deterministic OHLC replay for long/short candidates, stop/target/horizon exit, and net cost computation.
- If stop and target occur in the same OHLC bar, replay marks it unresolved rather than assuming a favorable path. Missing bars are unresolved, not fabricated.
- Walk-forward reporting across TRAIN / VALIDATION / OOS / untouched HOLDOUT, context-isolated; reports Win Rate, net expectancy, Brier score and calibration error.
- Explicit gates for sample counts, temporal split order, unique outcome IDs, preregistration and source provenance.
- Research result cannot enable production promotion or signal execution.

## Limitations

- SQLite store is a persistence layer, not yet fed by an actual central-brain Shadow runtime stream.
- Replay needs broker-specific bid/ask and executable order assumptions, actual time bars, gap/rollover handling, and realistic per-symbol contract cost settings. Current generic bps costs are research inputs.
- A single OHLC bar cannot identify intrabar path; ambiguous stop/target cases are withheld.
- Walk-forward report is not enough alone: dependence-robust/block bootstrap, multiple-testing correction, regime shift analysis, and independent review remain required.
- No real OOS market outcomes or provider credentials were supplied/connected in this work; tests use synthetic fixtures.
- Central arbiter remains unauthorised for operational signal delivery. No merge/deploy.

## CI

Dedicated workflow `.github/workflows/independent-market-intelligence-ci.yml` runs pytest and compileall. Check latest run before claiming pass.