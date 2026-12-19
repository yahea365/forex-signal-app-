# Research Milestone 27 — Calendar-Bound Market Decision Context

## Implemented
- Session calendar snapshots now have deterministic content-addressed IDs over
  timestamp, derived session, active windows, source IDs, and schedule versions.
- Snapshot provenance includes all configured schedules, including off-hours
  snapshots, rather than only schedules that happen to be active.
- `bind_session_calendar_snapshot` binds the calendar-derived session label,
  snapshot ID, and source IDs into the market context and recomputes its context
  fingerprint.
- The full four-family intelligence cycle now requires a verified session
  snapshot. A manually supplied session label alone is insufficient.
- The session/calendar specialist must reference the exact snapshot ID, exact
  derived session label, and exact schedule source set. Mismatches fail closed.
- The snapshot timestamp must equal the market context timestamp.
- Specialist tests now bind their session evidence to a generated schedule
  snapshot rather than using an unverified calendar flag.

## Boundaries
This is provenance binding, not vendor authentication. Schedule source IDs and
versions are asserted by the schedule configuration owner. The session calendar
does not yet encode broker-specific maintenance breaks, holiday early closes,
instrument-specific pauses, or exceptional schedules. The session specialist's
liquidity/alignment inputs remain explicit upstream evidence and must be
independently validated.

## Next
1. Add per-instrument holiday/maintenance/early-close overrides and validate
   schedule configuration against trusted source artifacts.
2. Derive candle start/end from the exact per-instrument candle schedule and
   require its schedule ID on every OHLC observation.
3. Bind news event windows and revision lineage to the same market context.
4. Add cost-reconciled closed outcome ingestion and independent tool reevaluation
   before any new tool can receive approval.
