# Research Milestone 36 — Independent Approval for Event Relevance Profiles

## Objective
Ensure the instrument/event exposure map is not treated as trusted merely
because it has a version and source label. A profile used in a complete market
cycle must carry a separate reviewer attestation bound to its exact contents.

## Implemented
- Added approval artifact ID, SHA-256, reviewer ID, timezone-aware approval time,
  and canonical approval payload to each instrument event relevance profile.
- Approval payload binds the profile ID, exact symbol, asset class, currencies,
  impact levels, event categories, source/version, reviewer, approval time,
  approval artifact ID, and PASS result.
- Profile validation recomputes both the content hash and exact scope. Altered
  payloads, wrong scope, incomplete metadata, and unapproved profiles fail closed.
- Instrument event-state classification requires a valid approval attestation.
  The persistent profile registry also refuses to register unapproved profiles.
- Approval metadata is included in the persisted profile content hash. Profile
  identity remains based on the scientific configuration, while the attestation
  is checked separately.
- Added tests for missing approval, tampered digest, tampered payload, and
  registry behavior with reviewed profiles.

## Boundaries
The hash verifies payload integrity, not the real-world identity or competence
of the reviewer. The reviewer ID is an auditable claim, not a cryptographic
signature. A trusted review workflow must issue and protect attestations outside
this module. This code cannot itself certify that a profile's economic mapping is
scientifically correct.

No external data feed or operational signal path is connected.

## Next steps
1. Add trusted reviewer identity verification or signed attestations.
2. Require independent domain review for each new instrument and event category.
3. Link profile approval artifacts to the preregistration and OOS event-study
   evidence that justifies each exposure.
4. Keep profile versions immutable and re-evaluate every changed version before
   it can be used in a full market-intelligence cycle.
