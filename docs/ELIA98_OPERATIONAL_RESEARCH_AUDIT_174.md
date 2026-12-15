# ELIA98 Operational Research Audit — AUDIT-174

Date: 2026-12-14  
Branch: `feature/elia98-isolated-module-20261213`  
Scope: reproducible archive provenance and fail-closed historical tick acquisition. No merge, production release, or Railway deployment.

## 174.1 — Archive provenance attached to each downloaded tick

The Dukascopy Bid/Ask iterator now records, for each returned tick:
- UTC archive date and requested archive URL;
- HTTP status;
- local retrieval timestamp in milliseconds;
- SHA-256 of the exact compressed BI5 response payload;
- ETag and Last-Modified response headers when supplied;
- original tick identity, provider event timestamp, Bid/Ask, volumes and explicit unknown historical availability.

The payload hash identifies the exact downloaded archive bytes. Retrieval time is evidence of when this research process downloaded the archive; it is **not** evidence of when a trading system originally received the historical tick.

A new `iter_dukascopy_archive_days` interface also emits one record for every requested symbol/day, including `DOWNLOADED`, `EMPTY`, and `NOT_FOUND` results. Each day record carries retrieval time, HTTP status, URL, payload hash and available HTTP validators. The legacy tick iterator remains compatible and yields only tick rows.

## 174.2 — Fail-closed handling of incomplete downloads

Timeout and network errors now raise `DUKASCOPY_ARCHIVE_DAY_FETCH_FAILED` instead of silently skipping a day. This prevents a partial multi-day sample from being mistaken for a complete one.

HTTP 404/410 remain recognized as absent archive-day responses and are skipped. A separate day-level archive manifest is still needed to preserve the complete list of requested dates and distinguish empty/missing archive days from days with zero returned records.

Malformed BI5 record lengths remain rejected by the decoder.

## 174.3 — CI trigger coverage

The push path filter now includes:
- `app/dukascopy_history_provider.py`
- `tests/test_dukascopy_history_provider.py`
- `tests/test_elia98_tick_replay.py`

This ensures the archive decoder and replay tests are included when those files change on the isolated research branch.

## 174.4 — Added regression tests

Added tests for:
- archive retrieval timestamp and payload SHA-256;
- archive date, URL, ETag and Last-Modified metadata;
- malformed BI5 record length rejection;
- continuing after an expected 404 archive-day response;
- failing closed on a network timeout.

## Remaining limits

- Historical system-availability timestamps remain unknown; archive retrieval metadata does not reconstruct them.
- No actual feed-arrival telemetry or preregistered latency reconstruction is available yet.
- Day-level archive results are now exposed by an iterator; persistence into a durable dataset manifest/index is still pending.
- Tick touch outcomes are not broker fills.
- Fill probability, economic replay, walk-forward/OOS, purge/embargo/CPCV and scientific acceptance have not been executed.
- No real historical dataset has yet been declared complete or accepted.

## Status

- Per-tick archive provenance: IMPLEMENTED on isolated branch.
- Network-gap fail-closed behavior: IMPLEMENTED on isolated branch.
- Malformed archive guard and regression tests: ADDED; CI: first run exposed one fixture-only failure (January archive path encoded with the wrong zero-based month); 58 other tests passed. The fixture was corrected to Dukascopy's zero-based month path. A post-correction CI result has not yet been observed.
- Push-trigger coverage: UPDATED.
- Historical availability reconstruction: UNRESOLVED.
- Dataset completeness: NOT ESTABLISHED.
- Scientific acceptance: NOT ACCEPTED.
- ELIA QUANT core and production deployment: UNCHANGED.
