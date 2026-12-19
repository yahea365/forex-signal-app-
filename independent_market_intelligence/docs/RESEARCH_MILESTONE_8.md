# Research Milestone 8 — Opportunity Lifecycle Audit

## Implemented
- Added append-only `LifecycleEvent` records for PROPOSED, ACCEPTED, REJECTED, WATCHLIST, BLOCKED, EXPIRED, MISSED, WEAK_ACCEPTED and CLOSED.
- Every event requires candidate/opportunity identity, one of the four research families, symbol/session/regime/news-state/timeframe, snapshot/time, reason code and source lineage.
- Outcomes are admitted to outcome metrics only when explicitly marked closed and OOS.
- SQLite audit reports latest state per opportunity while retaining all historical events, rejection/block/expiry reasons, family/context counts, accepted outcomes and rejected/missed OOS outcomes.
- The report is diagnostic only and explicitly states candidate suppression, signal delivery and trade execution are disabled.

## Boundaries and limitations
- This is a persistence/reporting primitive; it is not connected to a live provider or the central runtime feed.
- The code does not infer a candidate's later outcome. A separate deterministic replay with valid, supplied bars must produce that record.
- OOS labels and source provenance are caller-supplied; this component validates explicit flags and fields but cannot prove that the caller's split is genuinely untouched.
- Latest-state selection is timestamp plus event ID ordering. Producers must supply consistent UTC event timestamps.
- No win-rate, profitability or production-readiness claim is made.
- Next: connect the lifecycle store to central shadow ingestion without changing central decision behavior, add replay-based rejected/missed follow-up, and report data-coverage gaps by family/context.
