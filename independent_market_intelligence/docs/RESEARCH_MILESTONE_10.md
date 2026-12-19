# Research Milestone 10 — Fail-Closed Temporal Evidence Validation

## Implemented
- Added a reusable temporal evidence audit for research evaluation manifests.
- Requires a timezone-aware snapshot timestamp and at least one evidence record.
- Requires each evidence record to include a unique evidence ID, source ID, and
  timezone-aware observation timestamp.
- Compares every evidence observation time against the declared snapshot time.
- Rejects look-ahead observations whose timestamp is later than the snapshot.
- Rejects missing manifests, timezone-naive timestamps, incomplete provenance,
  malformed records, and duplicate evidence IDs.
- The invention evaluator now independently runs this audit; a boolean
  `temporal_alignment` gate alone is not sufficient to pass evaluation.

## Safety and scientific limitations
- The validator verifies timestamp ordering in the supplied manifest. It cannot
  independently authenticate a vendor timestamp or prove that the source data itself
  was captured correctly; provenance authenticity remains a separate data-quality task.
- Temporal alignment is necessary but not sufficient for OOS validity or predictive skill.
- All inventions remain research-only. A passed gate set can yield at most
  VALIDATION_CANDIDATE, never production approval.

## Tests
- Valid observations at or before snapshot time.
- Future-dated look-ahead rejection.
- Missing and timezone-naive timestamp rejection.
- Duplicate evidence identity rejection.
