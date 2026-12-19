# Research Milestone 25 — Economically Mapped News Surprise

## Why this milestone exists
A positive actual-minus-forecast surprise is not universally bullish for the
currency that published the indicator. Higher inflation, stronger employment,
growth, central-bank decisions, and policy-sensitive indicators can have
different or regime-dependent implications. Treating every positive surprise as
currency-positive can invert the decision engine during important releases.

## Implemented
- EconomicEvent now supports an explicit `currency_effect_sign`:
  - `+1`: a positive standardized surprise is supportive for that currency.
  - `-1`: a positive standardized surprise is adverse for that currency.
  - `0`: the event is explicitly neutral for directional scoring.
  - `None`: event semantics are not mapped and cannot create directional bias.
- Raw surprise is calculated from (actual - forecast) / explicit standard
  deviation, then multiplied by the event-specific currency effect sign.
- Raw actual/forecast observations take precedence over aggregate fallback maps.
  If raw observations exist but are unmapped, the processor does not silently
  fall back to a potentially contradictory aggregate signal.
- Unmapped event IDs are surfaced in limitations and facts; evidence quality is
  reduced according to the mapped share of observed events.
- An actual value observed before its scheduled release timestamp is rejected.
- Context fingerprints now include the event semantic direction, preventing
  assessments from being reused after event interpretation changes.
- Tests cover adverse USD surprise interpretation, unmapped-event fail-closed
  behavior, and early actual publication rejection.

## Boundaries
The sign is a source-backed economic interpretation supplied by the event
taxonomy, not learned automatically by this module. It can vary by policy regime,
central-bank reaction function, event type, and market expectations. This
milestone does not claim that a static sign is always correct; ambiguous or
regime-dependent events should be explicitly marked unmapped until a validated
conditional model exists. The module still does not fetch calendars or actual
releases itself, authenticate vendors, or create production signals.

## Next
1. Version and validate the event taxonomy by event ID, currency, regime, and
   policy regime; maintain a separate mapping artifact with provenance.
2. Model event windows (pre-release, release, post-release) from scheduled and
   observed timestamps with configurable horizons and DST-safe calendars.
3. Separate first-release actuals from revisions and preserve revision lineage.
4. Evaluate event-specific surprise effects with walk-forward samples and
   uncertainty intervals before approving event-scoped tools.
