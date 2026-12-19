# Research Milestone 32 — Immutable Economic Event Revision Ledger

## Objective
Preserve the exact economic-calendar revisions known at each historical decision
time. A later schedule correction or cancellation must not rewrite the event
information that the decision engine could actually have seen.

## Implemented
- Added `EconomicEventRevision` with event/revision IDs, monotonic revision
  number, SCHEDULED/RELEASED/CANCELLED status, schedule, actual/forecast,
  observation and capture timestamps, source record identity, and exact raw
  payload bytes.
- Raw payload SHA-256 is computed from the exact bytes supplied by the collector.
  Missing payloads, malformed statuses, invalid times, release-before-schedule,
  actual values on non-released revisions, and capture-before-observation fail.
- Added SQLite append-only `economic_event_revisions` storage with UPDATE and
  DELETE protection triggers and unique event/revision identities.
- Revisions must advance monotonically per event and their observation times
  cannot move backward.
- `snapshot_as_of` only uses revisions both observed and captured by the
  requested decision timestamp. It selects the latest revision known then,
  applies cancellations, and returns active events, revision IDs, source IDs,
  raw-payload hashes, and a content-derived snapshot ID.
- `classify_as_of` connects the immutable event history to the event-regime
  classifier and retains ledger snapshot/revision lineage in the resulting
  EventStateSnapshot. Binding that snapshot transfers the lineage into the
  MarketContext fingerprint.
- Added tests for corrected schedules, cancellations, delayed release capture,
  observation-time reversal, append-only protection, and context lineage.

## Boundaries
The ledger proves integrity of the bytes stored in this database and preserves
as-of revision history. It does not prove that the vendor was truthful, that the
collector clock was correct, or that a source ID represents an authenticated
provider. The caller must supply raw source bytes and trustworthy observation
and capture timestamps. Vendor signatures, independent calendar cross-checks,
and correction-feed completeness remain future work.

No live calendar provider, broker feed, signal delivery, or trade execution is
connected. This remains a research/shadow subsystem.

## Next steps
1. Add vendor signature verification or independently authenticated feed
   attestations, plus cross-vendor conflict resolution.
2. Add cancellation/reinstatement and late-release edge cases with explicit
   as-of replay guarantees.
3. Link event revision snapshots to raw news articles, policy statements,
   central-bank releases, and market reactions without lookahead.
4. Evaluate pre/release/post windows on chronological OOS data separately for
   each family, session, instrument, and impact class.
