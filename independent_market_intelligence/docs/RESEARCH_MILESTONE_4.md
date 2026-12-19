# Research Milestone 4 — Central Decision Shadow Adapter

## Purpose
Create a pure, fail-closed boundary between central-brain candidate decisions and
the shadow audit lifecycle. It preserves all four research families, context,
disposition/rejection reasons, timestamps, snapshot identity, and provenance.

## Safety and evidence rules
- The adapter does not generate candidates, rank candidates, deliver signals,
  trade, or mutate the central brain.
- It accepts only actual candidate records in recognized result collections.
- Family names outside SCALP, SWING, MULTI_DAY, FUTURE_TURNING_POINT are ignored.
- Naive timestamps are rejected; valid timestamps normalize to UTC.
- Missing symbol/session/regime/snapshot/time remain missing. No inferred values
  are used to make metadata look complete.
- Accepted, rejected, watchlist, and unspecified dispositions are all logged;
  rejection reasons are preserved to audit missed opportunities and over-filtering.
- Stable candidate IDs deduplicate repeated records; fallback IDs are content-derived.
- Each event explicitly sets shadow_only=true, delivery_enabled=false,
  execution_enabled=false.

## Integration status
This adapter is a separately testable normalization boundary. It is not yet
wired into the central brain or live market provider because the central result
schema must be verified against the actual repository source before integration.
No operational signal release or production promotion is authorized by this milestone.
