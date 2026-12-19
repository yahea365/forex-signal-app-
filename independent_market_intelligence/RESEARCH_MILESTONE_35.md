# Research Milestone 35 — Persistent Instrument Event Exposure Registry

## Objective
Persist instrument-specific event relevance profiles as immutable, versioned
research configuration. A profile update must create a new explicit version;
the system must never silently select the newest profile.

## Implemented
- Added `SQLiteEventRelevanceRegistry` with append-only profile storage.
- Each record stores the exact symbol, asset class, relevant currencies,
  impact levels, event categories, source/version, registration time, profile
  identity, and canonical JSON SHA-256.
- Registry reads recompute the content hash and profile identity before returning
  a profile.
- Duplicate symbol/version and profile IDs are rejected. UPDATE and DELETE are
  blocked by database triggers.
- Callers must request an exact symbol and version. There is deliberately no
  implicit "latest" lookup, because a newer mapping must not silently change a
  historical or running decision context.
- Added tests for independent EURUSD/GBPUSD profiles, category preservation,
  duplicate version rejection, append-only protection, and exact-version lookup.

## Boundaries
The registry preserves reviewed configuration but does not prove that the
profile author or source is trusted. Profiles still need independent domain
review and historical event-study validation. Registry storage is not yet
connected to a live news provider or a production decision service.

## Next steps
1. Add profile approval attestations and separate reviewer identities before
   profiles can be loaded by the full research cycle.
2. Connect profile version and hash to event snapshots and all outcome ledgers.
3. Build reviewed event maps for indices, bonds, metals, energy, equities,
   commodities, and crypto.
4. Evaluate profile changes through preregistered OOS comparisons; never switch
   a running family based on a short performance streak.
