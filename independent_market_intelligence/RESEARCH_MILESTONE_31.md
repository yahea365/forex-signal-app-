# Research Milestone 31 — Source-Bound Economic Event Regime

## Objective
Derive the market event regime from explicit economic-calendar evidence and bind
that classification to the exact market snapshot. This prevents a caller from
silently labeling a market NORMAL, PRE_EVENT, RELEASE, or POST_EVENT without
showing the event schedule and observation lineage used to make that decision.

## Implemented
- Added `EventStateSnapshot` with a canonical content-derived snapshot ID,
  exact as-of timestamp, complete event ledger IDs, triggering event IDs,
  calendar/event source IDs, impact filter, and explicit time-window policy.
- Added `classify_event_state`:
  - PRE_EVENT is derived from a scheduled future event within the configured
    pre-event window (default 30 minutes).
  - RELEASE is derived from a published actual whose explicit observed_at time
    is within the configured release window (default 2 minutes).
  - POST_EVENT is derived from a published actual within the configured
    post-event window (default 30 minutes).
  - NORMAL is returned only when no configured event window is active.
- Default classification uses HIGH-impact events. Currency and impact filters
  are explicit and configurable; no event impact or currency relationship is
  guessed.
- Simultaneous events use deterministic precedence: RELEASE, PRE_EVENT,
  POST_EVENT, then NORMAL. Trigger event IDs remain visible for audit.
- Past events without actual values fail closed. Actual values cannot be treated
  as available before the scheduled event or before the recorded observation.
- Added `bind_event_state_snapshot` to bind event regime, event IDs, source IDs,
  and timestamp to the exact MarketContext. A mismatched timestamp or event
  ledger is rejected.
- Full four-family market cycles now require both a verified session-calendar
  snapshot and a verified event-calendar snapshot, including when no event is
  expected. The news specialist must use the exact event snapshot and source IDs
  bound to that market context.
- Added boundary, precedence, relevance-filter, source completeness, past-event,
  ledger mismatch, and specialist snapshot-mismatch tests.

## Safety and scientific boundaries
This is a deterministic event-regime classifier, not an economic calendar feed.
The caller still must supply a complete and trustworthy calendar, explicit
actual/forecast values, observed_at timestamps, currency mappings, and source
identifiers. The `calendar_complete` flag is a source-side attestation and is
not cryptographic proof. Event time windows are configurable defaults, not
empirically optimized values. News classification is not a trade signal and
cannot override family-specific risk, cost, or validation gates.

The implementation does not connect to a news vendor, central-bank API, broker,
or production data service. No live signals or orders are enabled.

## Next steps
1. Add signed or otherwise authenticated calendar snapshots and independent
   feed cross-checks, including correction/cancellation handling.
2. Add instrument-specific event relevance maps (including index/commodity
   exposure) rather than assuming every currency event affects every symbol.
3. Validate event-window lengths and post-release volatility behavior on
   chronological OOS data, separately for all four families and sessions.
4. Add scheduled-event revisions and actual-release version history so a later
   corrected calendar entry cannot rewrite what was known at decision time.
