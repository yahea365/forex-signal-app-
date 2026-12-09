# ELIA QUANT — independent research branch

This branch is an isolated development line based on the ELIA TRADE codebase.
The `main` branch is not modified. The first milestone adds a separate
research-only probabilistic forecast module under `app/quant_lab/`.

## Current milestone: v0.1.0
- Keeps the existing eight-core ELIA implementation intact as the baseline.
- Adds an independent M15 research forecast for EURUSD and GBPUSD.
- Adds a constrained GARCH(1,1)-style volatility recursion, a transparent
  TREND/RANGE/STRESS regime classifier, and deterministic block-bootstrap
  distributions for 30m, 4h and 24h horizons.
- Requires at least 160 uninterrupted M15 candles and rejects stale timestamps.
- Marks all output UNCALIBRATED / RESEARCH_ONLY. It must not be interpreted as
  a win probability or a trade instruction.
- No broker connection, credentials, order placement or auto-trading.

## Separation rule
The new engine is not wired into the production API or the original eight-core
pipeline yet. Integration is a later milestone after isolated tests, interface
review, and forward-paper evaluation. This prevents experimental forecasts
from silently changing ELIA TRADE signals.

## Next milestones
1. Add unit tests for data gaps, stale bars, malformed OHLC and deterministic output.
2. Build an independent forward-forecast ledger and calibration report.
3. Add optional trained ML models only after walk-forward evidence supports them.
4. Integrate the quant branch into a separate app/service and compare both systems
   on identical market snapshots.
5. Produce Android package only after the independent app passes build and device checks.
