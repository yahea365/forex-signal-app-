# Research Milestone 30 — Adaptive Invention Pipeline Integration

## Implemented
- Extended `ResearchContext` with an optional, validated event-state dimension.
  Event-state scope now participates in need identity, invention identity,
  persisted context, and evaluator scope checks when supplied.
- Added `run_adaptive_invention_pipeline`, connecting scoped capability gaps
  emitted by the central market decision engineer to the existing persisted
  invention orchestrator.
- Each invention request becomes a distinct ResearchContext bound to family,
  symbol, session, regime, event state, and originating market-decision ID.
- The pipeline uses the existing need detector, multi-disciplinary invention
  composer, immutable registry, and independent evaluator.
- Each request requires explicit baseline and preregistration IDs. Missing
  preregistration returns `AWAITING_PREREGISTRATION` and creates no invention.
- Evaluation remains separate: candidate inventions are not approved merely
  because they were composed or persisted. An evaluator evidence bundle must be
  supplied for each invention ID.
- All pipeline outputs remain research-only; production promotion, signal
  delivery, and trade execution remain disabled.

## Boundaries
This is an orchestration bridge, not an autonomous source of scientific truth.
It does not invent baseline definitions, fabricate preregistration approvals,
create missing component implementations, or synthesize evaluation results.
The component catalog and evaluator evidence remain explicit inputs. Event-state
scope is now preserved, but all source evidence still needs independent
authentication and temporal validation.

## Next
1. Add a persistent, versioned component catalog with compatibility contracts
   and explicit RESEARCH_ONLY / VALIDATION_CANDIDATE / APPROVED states.
2. Connect candidate tool versions to the exact evaluator-issued approval
   artifacts and cost-reconciled OOS/holdout bundles.
3. Add automatic post-session and post-event self-audits to create scoped
   capability requests without auto-approving new tools.
4. Finish the full hypothesis-family correction: each p-value must be bound to
   its own preregistered paired evidence, not merely supplied in one list.
