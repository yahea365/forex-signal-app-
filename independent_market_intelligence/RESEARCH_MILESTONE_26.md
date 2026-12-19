# Research Milestone 26 — DST-Safe Session and Candle Calendar

## Implemented
- Added a configurable session calendar using IANA time zones rather than fixed
  UTC offsets. London and New York daylight-saving changes are resolved
  independently.
- Session schedules require explicit timezone, weekdays, local open/close times,
  source ID, version, and optional holiday dates. No broker schedule is assumed.
- Supports overnight sessions, explicit overlap classification, off-hours, and
  holiday exclusions.
- Ambiguous or nonexistent local times during DST transitions fail closed rather
  than silently selecting a fold or inventing a clock time.
- Added candle-window calculation from an explicit instrument/timeframe interval,
  UTC anchor, source ID, and schedule version. Exact boundaries start a new candle.
- Tests cover London/US DST, overlap, overnight session, holidays, off-hours,
  ambiguous/nonexistent local times, and M5 boundaries.

## Boundaries
This is a deterministic schedule engine, not a market calendar feed. Correctness
depends on supplying broker/instrument-specific schedule definitions and current
holiday exceptions. It does not infer a provider's candle alignment, weekend
maintenance breaks, early closes, or special sessions. Those must be supplied
as versioned configuration. The IANA timezone database provides timezone rules;
it does not authenticate the schedule source.

## Next
1. Add instrument-specific trading breaks, holidays, early closes, and exceptional
   sessions as versioned schedule evidence.
2. Connect schedule snapshots to MarketContext and specialist evidence so session
   labels cannot be manually contradicted.
3. Add a timestamped news-event lifecycle with pre/release/post windows and
   first-release/revision lineage.
4. Require the exact candle schedule ID on every price-series observation.
