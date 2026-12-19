import sqlite3

import pytest

from app.research.evidence_receipts import EvidenceReceiptStore


def receipt(**overrides):
    data = {
        "evidence_id": "bars-1",
        "source_id": "vendor-bars-v1",
        "source_record_id": "EURUSD-M5-20261219T0955Z",
        "observed_at": "2026-12-19T09:59:00Z",
        "captured_at": "2026-12-19T09:59:01Z",
        "content_sha256": "a" * 64,
        "snapshot_time": "2026-12-19T10:00:00Z",
        "metadata": {"symbol": "EURUSD", "timeframe": "M5"},
    }
    data.update(overrides)
    return data


def test_receipt_is_persisted_idempotently_and_verifies_as_of_snapshot():
    db = sqlite3.connect(":memory:")
    store = EvidenceReceiptStore(db)
    assert store.record_receipt("snap-1", receipt()) is True
    assert store.record_receipt("snap-1", receipt()) is False
    result = store.verify_snapshot("snap-1", "2026-12-19T10:00:00Z")
    assert result["passed"] is True
    assert result["receipt_count"] == 1
    assert result["vendor_authenticity_proven"] is False
    db.close()


@pytest.mark.parametrize("changes,expected", [
    ({"content_sha256": "bad"}, "INVALID_CONTENT_SHA256"),
    ({"observed_at": "2026-12-19T10:00:01Z"}, "RECEIPT_LOOKAHEAD_OBSERVATION"),
    ({"captured_at": "2026-12-19T10:00:01Z"}, "RECEIPT_CAPTURE_AFTER_SNAPSHOT"),
    ({"captured_at": "2026-12-19T09:59:01"}, "TIMEZONE_REQUIRED_CAPTURED_AT"),
    ({"source_record_id": ""}, "RECEIPT_FIELDS_MISSING:source_record_id"),
])
def test_receipt_validation_fails_closed(changes, expected):
    db = sqlite3.connect(":memory:")
    store = EvidenceReceiptStore(db)
    with pytest.raises(ValueError, match=expected):
        store.record_receipt("snap-1", receipt(**changes))
    assert db.execute("SELECT COUNT(*) FROM evidence_receipts").fetchone()[0] == 0
    db.close()


def test_receipts_are_append_only_at_database_level():
    db = sqlite3.connect(":memory:")
    store = EvidenceReceiptStore(db)
    store.record_receipt("snap-1", receipt())
    with pytest.raises(sqlite3.IntegrityError, match="EVIDENCE_RECEIPTS_APPEND_ONLY"):
        db.execute("UPDATE evidence_receipts SET source_id='forged' ")
    with pytest.raises(sqlite3.IntegrityError, match="EVIDENCE_RECEIPTS_APPEND_ONLY"):
        db.execute("DELETE FROM evidence_receipts")
    db.close()


def test_same_receipt_identity_cannot_be_silently_replaced_by_changed_content():
    db = sqlite3.connect(":memory:")
    store = EvidenceReceiptStore(db)
    store.record_receipt("snap-1", receipt())
    changed = receipt(content_sha256="b" * 64)
    assert store.record_receipt("snap-1", changed) is True
    result = store.verify_snapshot("snap-1", "2026-12-19T10:00:00Z")
    assert result["receipt_count"] == 2
    assert result["passed"] is False
    assert "DUPLICATE_EVIDENCE_ID:bars-1" in result["reason_codes"]
    db.close()


def test_raw_payload_receipt_hashes_exact_bytes_and_detects_tampering():
    db = sqlite3.connect(":memory:")
    store = EvidenceReceiptStore(db)
    payload = b'{"symbol":"EURUSD","close":1.0842}'
    assert store.record_payload_receipt(
        "snap-raw", evidence_id="bars-raw-1", source_id="provider-v1",
        source_record_id="record-001", observed_at="2026-12-19T09:59:00Z",
        captured_at="2026-12-19T09:59:01Z", payload=payload,
        snapshot_time="2026-12-19T10:00:00Z",
    ) is True
    receipt_id = db.execute(
        "SELECT receipt_id FROM evidence_receipts"
    ).fetchone()[0]
    assert store.verify_content(receipt_id, payload)["matches"] is True
    mismatch = store.verify_content(receipt_id, b'{"symbol":"EURUSD","close":1.0999}')
    assert mismatch["matches"] is False
    assert mismatch["reason"] == "CONTENT_HASH_MISMATCH"
    assert store.verify_content("missing", payload)["reason"] == "RECEIPT_NOT_FOUND"
    db.close()


def test_payload_receipt_rejects_non_bytes_and_empty_payload():
    db = sqlite3.connect(":memory:")
    store = EvidenceReceiptStore(db)
    for payload in ("not bytes", b""):
        with pytest.raises(ValueError, match="RAW_SOURCE_PAYLOAD_BYTES_REQUIRED"):
            store.record_payload_receipt(
                "snap", evidence_id="ev", source_id="feed", source_record_id="r",
                observed_at="2026-12-19T09:59:00Z",
                captured_at="2026-12-19T09:59:01Z", payload=payload,
                snapshot_time="2026-12-19T10:00:00Z",
            )
    db.close()
