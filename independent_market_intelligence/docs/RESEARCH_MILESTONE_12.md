# Research Milestone 12 — Immutable Source Evidence Receipts

## Scope and safety

This milestone extends only the independent Market Intelligence Shadow research branch. It does not connect to ELIA QUANT or ELIA98, does not alter production services, and does not enable signal delivery, trading, or invention promotion.

## Implemented

- Added `EvidenceReceiptStore`, sharing the existing Shadow SQLite database.
- Receipts record snapshot ID, evidence ID, source ID, source-record ID, source observation time, collector capture time, SHA-256 content digest, and optional metadata.
- `record_payload_receipt` hashes the exact non-empty raw response bytes supplied by the collector before recording the receipt. `verify_content` recomputes the digest against later-supplied bytes and detects mismatches.
- All timestamps must be timezone-aware and are normalized to UTC.
- Observation and capture timestamps later than the declared snapshot boundary are rejected.
- Exact duplicate receipts are idempotent.
- Distinct content hashes for the same evidence identity are retained as separate receipt records; the snapshot audit flags duplicate evidence IDs instead of silently choosing one.
- SQLite triggers reject UPDATE and DELETE operations on the receipt table.
- Central Shadow ingestion persists complete source receipts and reports per-snapshot receipt audits. Missing receipt fields do not get inferred from candidate timestamps.

## Receipt input contract

```json
{
  "evidence_id": "bars-1",
  "source_id": "vendor-bars-v1",
  "source_record_id": "EURUSD-M5-20261219T0955Z",
  "observed_at": "2026-12-19T09:59:00Z",
  "captured_at": "2026-12-19T09:59:01Z",
  "content_sha256": "<64 lowercase hexadecimal characters>",
  "metadata": {"symbol": "EURUSD", "timeframe": "M5"}
}
```

The enclosing central candidate must supply its own snapshot ID and timezone-aware snapshot timestamp.

## Important limits

The raw-byte API can prove that a stored digest matches the exact bytes passed to the collector and can later detect content mismatch when those bytes are supplied again. It does not independently authenticate the vendor, prove the provider's publication time, or prevent an administrator with direct database/filesystem control from replacing the database and its triggers. The central adapter path still receives externally supplied receipt metadata; it cannot hash provider bytes unless the collector calls `record_payload_receipt` with those bytes. Stronger assurance requires hashing raw response bytes at collection time, signed collector attestations, immutable/WORM storage, trusted clock synchronization, and provider-side receipts or audit logs.

A passing receipt audit is a provenance consistency check, not scientific validation or proof of market-data authenticity.

## Verification

The CI run associated with this milestone must pass the complete research test suite and compile check before the milestone is treated as software-verified. No invention is promoted by this work.
