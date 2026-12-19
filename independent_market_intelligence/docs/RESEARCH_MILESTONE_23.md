# Research Milestone 23 — Invention Evaluation Scope Isolation

## Implemented

- Every evaluation must explicitly declare its evaluation scope.
- The evaluator checks exact equality against the invention's immutable context:
  horizon/family, symbol, session, and market regime.
- The evaluator also binds the evidence to the invention's declared baseline ID
  and preregistration ID.
- Missing or mismatched scope adds
  `EVALUATION_SCOPE_MISSING_OR_MISMATCHED` and prevents candidate acceptance.
- Scope status is returned in the evaluation gate map for audit visibility.

## Why this matters

A SCALP invention must not accidentally inherit SWING or MULTI_DAY results.
Likewise, an invention must not be evaluated against a different baseline or
preregistration while retaining its original identity. These checks protect
the independent research families and their experiment lineage.

## Limits

The scope fields are explicit claims in the submitted evidence bundle. The
content-hashed gate artifacts bind their attestations to the invention and
preregistration, but source authenticity and actual experimental execution
still require independently controlled evidence custody.

All work remains isolated Shadow research. No production promotion, signal
delivery, merge, or deployment is enabled.
