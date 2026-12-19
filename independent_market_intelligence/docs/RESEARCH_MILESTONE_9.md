# Research Milestone 9 — Persistent Evidence-to-Invention Audit Cycle

## Implemented
- Added a SQLite-backed append-only registry for research cycles, detected needs,
  composed inventions, and scientific evaluation records.
- Added deterministic cycle identities bound to context, evidence payload, baseline,
  preregistration, and component specifications.
- Added deterministic need identities bound to detector, context, evidence references,
  description, measurable target, severity, and provenance.
- Bound invention identities to need identities, component kinds/versions/contracts,
  context, baseline, and preregistration.
- Added collision checks: an existing identity with different content raises an
  explicit identity-collision error rather than overwriting the earlier record.
- Added evaluation history keyed by invention, evidence-bundle identity, evidence hash,
  and evaluated result. Replaying the same evaluation is idempotent; a distinct
  holdout/evidence bundle is retained as a separate evaluation.
- Connected the orchestrator to the existing Shadow pipeline using the same SQLite
  connection. The pipeline can now persist cycle, need, invention, and optional
  evaluation records alongside opportunity lifecycle and replay audit records.
- Added integration tests for persistence, idempotency, evidence lineage, distinct
  evidence cycles, and Shadow-pipeline integration.

## Scientific status semantics
- A generated invention remains a HYPOTHESIS.
- A successful gate evaluation yields VALIDATION_CANDIDATE only; it is not scientific
  approval and never authorizes operational use.
- Failed or incomplete evidence is retained with explicit reason codes.
- No automatic promotion path to a live signal engine or production architecture exists.

## Safety and scope
- This module is research-only and Shadow-only.
- Signal delivery, broker execution, and automatic tool switching remain disabled.
- No merge, deployment, or modification of ELIA QUANT / ELIA98 was performed.
- CI verifies software behavior and syntax; it does not prove predictive validity,
  profitable performance, statistical power, or independent OOS success.

## Verified CI
- Research test suite: 61 passed on commit
  `a5e8d257e531b9eb0633528aec537d9ffe688747`.
- Compile check: successful on the same commit.
- The follow-up ordering-only commit is also checked separately by GitHub Actions.


## Unified central audit output
- The Shadow pipeline now emits `central_research_audit`, a compact cross-registry
  summary of stored Shadow events, closed OOS outcomes, opportunity lifecycle states,
  and invention-registry counts.
- The registry is initialized against the same SQLite connection used by the Shadow
  event store, so the audit is consolidated without introducing a second database.
- CI on commit `e584e417bdab6c04624a21a8432da5ad3f83f1a1`: 61 tests passed and
  module compilation succeeded.
