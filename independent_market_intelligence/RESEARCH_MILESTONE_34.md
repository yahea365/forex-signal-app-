# Research Milestone 34 — Event Categories and Instrument Exposure

## Objective
Extend event relevance beyond a currency-only filter. An event can be relevant
to an instrument because of its currency, impact class, and explicit economic
category. The news specialist must use the same scope as the event-state engine.

## Implemented
- Added a normalized, explicit `category` field to economic event records. The
  default is GENERAL; callers must provide a classified category for more
  specific routing.
- Added optional `event_categories` to instrument event relevance profiles.
  When configured, only those categories can activate event windows for that
  instrument. An empty category list means all categories for the profile's
  explicitly declared currencies and impact levels.
- Event categories participate in profile identity and event snapshot hashes.
- Added relevant currency/category/impact filters to the bound MarketContext.
  These filters participate in the context fingerprint.
- The news specialist now applies the exact same instrument exposure scope when
  computing raw actual-versus-forecast surprises. An event excluded by the
  instrument profile cannot leak into its news direction or confidence.
- The immutable economic event revision ledger persists and restores event
  categories, preserving the category known at each historical as-of time.
- Added tests for USOIL-style energy-category relevance, simultaneous CPI and
  inventory events, category isolation in specialist calculations, and ledger
  round-trip persistence.

## Boundaries
Categories are source-provided classifications; this milestone does not build
or validate a universal event taxonomy. Currency/category mappings are explicit
configuration and do not establish causal impact. Some instruments require
multiple overlapping drivers (currency, rates, sector, supply, geopolitics,
weather, inventory, and policy). These must be added as distinct categories and
validated on historical event studies. No event category should be treated as
a guaranteed directional signal.

No external news feed is connected. No live signal delivery or execution is
enabled.

## Next steps
1. Define a governed event taxonomy with source lineage and correction history.
2. Build exposure profiles for indices, bonds, metals, energy, equities,
   commodities, and crypto using independent domain review.
3. Study event interactions, overlapping releases, surprise normalization,
   volatility expansion, and post-event drift by family and session.
4. Require walk-forward and untouched-holdout approval per instrument profile.
