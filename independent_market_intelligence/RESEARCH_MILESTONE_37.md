# Research Milestone 37 — Event Profile OOS Approval Lineage

## Objective
Strengthen instrument event-map approval so a reviewer cannot approve a profile
using only a manually asserted PASS label. The approval must be tied to a
preregistered event-study evaluation, a baseline, and an independently evaluated
OOS evidence bundle.

## Implemented
- Extended profile approval payload requirements with distinct evaluator and
  reviewer IDs, evaluation ID, evidence bundle ID, preregistration ID, baseline
  ID, OOS sample size, and minimum OOS sample size.
- Evaluator and reviewer must be different identities.
- OOS sample size must meet the declared minimum. Missing or insufficient
  samples block profile classification and registry registration.
- All lineage fields are included in the canonical approval hash and are
  checked during profile validation.
- Added tests for missing preregistration lineage, evaluator/reviewer collision,
  and insufficient OOS sample size.

## Boundaries
This is structural enforcement over an attestation payload. It does not
cryptographically authenticate the evaluator or reviewer, validate the
underlying event-study outcomes, or prove that the declared sample is independent.
The independent evaluator must produce evidence that itself passes the existing
temporal, economic, multiple-testing, baseline, holdout, and reproducibility
gates. A future trusted-signature layer is still required.

No live signal or trading capability is enabled.

## Next steps
1. Verify reviewer/evaluator identities through signed attestations.
2. Require the event-study evidence bundle to include immutable event revisions,
   matched pre/post market outcomes, cost accounting, and instrument scope.
3. Recompute OOS event-response metrics from the raw outcome ledger rather than
   accepting summary fields.
4. Maintain separate approved exposure profiles by instrument, family, session,
   event category, and regime where sample size supports it.
