# Research Milestone 6 — Central Shadow Ingestion and Coverage Audit

## Implemented
- Extended the central-result adapter to preserve source lineage, snapshot/event time,
  news-state labels, timeframe, and candle open/close boundaries when supplied.
- Added `central_shadow_ingest.py` to normalize central decision candidates and persist
  only records meeting the existing strict event-store schema.
- Added explicit coverage/missing-field counts and per-family candidate totals.
- Kept SCALP, SWING, MULTI_DAY, and FUTURE_TURNING_POINT as distinct audit scopes.
- Added tests for complete records, fail-closed missing provenance, and family separation.

## Safety and scientific limitations
- Shadow-only; signal delivery, broker execution, and automatic tool switching remain off.
- The adapter only recognizes candidate-shaped records in its supported result locations;
  it is not proof of complete live-market coverage.
- Missing news/timeframe/source metadata is surfaced, not guessed.
- News-state values are labels supplied by the source; this component does not validate
  an economic calendar, publish news, or guarantee no look-ahead by itself.
- Candle boundary timestamps are preserved for downstream temporal auditing; this
  component does not establish bar correctness or perform replay.
- No profitability, win-rate, OOS qualification, or production readiness is claimed.
