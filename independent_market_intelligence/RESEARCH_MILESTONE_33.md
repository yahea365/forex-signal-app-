# Research Milestone 33 — Instrument-Specific Event Relevance

## Objective
Prevent economic-news relevance from being inferred solely from an instrument's
name or from a generic currency list. Each instrument must have an explicit,
versioned exposure profile before a complete market-intelligence cycle can run.

## Implemented
- Added `InstrumentEventRelevanceProfile` with exact symbol, asset class,
  relevant currencies, impact levels, source ID, and version.
- Profile IDs are deterministic content identities. Invalid asset classes,
  missing currency exposure, duplicate currencies, unsupported impact levels,
  and missing provenance fail closed.
- Added `classify_event_state_for_instrument`, which uses the profile's declared
  currency and impact scope to classify event state. It does not parse the symbol
  or guess economic exposure.
- Event snapshots now carry the exact symbol and relevance-profile identity.
  Binding rejects a profile created for a different symbol.
- The profile identity and version participate in the MarketContext fingerprint.
- Complete four-family market cycles require an instrument-specific event
  relevance profile in addition to the session and event-calendar snapshots.
- Added tests for explicit exposure, symbol isolation, and required full-cycle
  profile lineage.

## Boundaries
This is a configurable exposure map, not an empirically validated causal model.
The profile author must decide which currencies and impact classes are relevant
for each instrument. Currency-only profiles do not yet represent every
commodity-specific, sector-specific, policy, supply, or geopolitical event.
A profile source ID and version provide traceability, not source authentication.
No market data feed or economic calendar vendor is connected.

## Next steps
1. Add event categories and instrument-specific causal exposure maps for indices,
   bonds, metals, energy, commodities, and crypto.
2. Independently validate each exposure profile on historical event studies and
   measure pre/post event behavior net of spread, slippage, and volatility.
3. Add conflicting-event aggregation and policy/central-bank communication
   parsing with source provenance and correction history.
4. Only then allow a tool approved for one instrument to be considered for another
   instrument after a separate preregistered evaluation.
