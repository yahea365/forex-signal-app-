# Research Milestone 22 — Content-Hashed Scientific Gate Evidence

## Implemented

- The evaluator no longer treats a map of caller-supplied booleans as scientific
  evidence for the eight required gates.
- Every gate requires a structured `gate_evidence` record containing:
  `passed`, `artifact_id`, a non-empty artifact payload, its SHA-256 digest,
  `evaluator_id`, timezone-aware `evaluated_at`, exact `invention_id`, and
  exact `preregistration_id`.
- The evaluator recomputes the canonical artifact SHA-256 and checks that the
  artifact itself names the expected gate and records `result=PASS`.
- Missing, altered, incorrectly scoped, or incomplete artifacts fail closed.
- The previous `gates={...: true}` field is no longer sufficient and is ignored
  for scientific gate acceptance.

## What this establishes — and what it does not

- It establishes content integrity and traceability within the submitted
  evidence bundle, and binds each attestation to a specific invention and
  preregistration.
- A matching hash does not authenticate the human, institution, software
  evaluator, data vendor, or underlying experiment. It does not prove that the
  artifact is truthful or that the underlying method is scientifically sound.
- Production-grade trust still requires signed attestations, controlled
  evaluator identities, immutable artifact storage, and independent review.
- All evaluations remain Shadow research-only; no production promotion,
  signal delivery, or trade execution is enabled.
