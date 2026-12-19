import tempfile
from pathlib import Path

from app.research.central_shadow_ingest import ingest_central_shadow_result
from app.research.shadow_event_store import ShadowEventStore


def central_record(**overrides):
    record = {
        "candidate_id": "cand-1", "family": "SCALP", "symbol": "EURUSD",
        "session": "LONDON", "regime": "TREND", "snapshot_id": "snap-1",
        "timestamp": "2026-12-19T10:00:00Z", "side": "BUY",
        "disposition": "ACCEPTED", "news_state": "NO_HIGH_IMPACT",
        "timeframe": "M5", "source_ids": ["feed:bars-v1"],
        "candle_open_time": "2026-12-19T09:55:00Z",
        "candle_close_time": "2026-12-19T10:00:00Z",
    }
    record.update(overrides)
    return record


def test_ingest_persists_fully_scoped_central_candidate_and_audits_context():
    with tempfile.TemporaryDirectory() as d:
        store = ShadowEventStore(Path(d) / "shadow.sqlite")
        result = ingest_central_shadow_result(store, {"candidates": [central_record(
            source_observations=[{
                "evidence_id": "bars-1", "source_id": "vendor-bars-v1",
                "source_record_id": "EURUSD-M5-20261219T0955Z",
                "observed_at": "2026-12-19T09:59:00Z",
                "captured_at": "2026-12-19T09:59:01Z",
                "content_sha256": "a" * 64,
            }]
        )]})
        assert result["normalized_candidates"] == 1
        assert result["persisted_candidates"] == 1
        assert result["family_counts"] == {"SCALP": 1}
        assert result["metadata_missing_counts"] == {}
        assert store.event_count("SCALP") == 1
        stored = store.db.execute("SELECT payload_json FROM shadow_events").fetchone()[0]
        assert "NO_HIGH_IMPACT" in stored and "M5" in stored
        assert "vendor-bars-v1" in stored and "2026-12-19T09:59:00Z" in stored
        assert result["source_receipts_persisted"] == 1
        assert result["source_receipt_results"][0]["persisted"] is True
        assert result["source_receipt_audits"][0]["passed"] is True
        receipt = store.db.execute("SELECT content_sha256 FROM evidence_receipts").fetchone()[0]
        assert receipt == "a" * 64
        assert result["signal_delivery_enabled"] is False
        assert result["trade_execution_enabled"] is False
        store.close()


def test_ingest_fails_closed_for_missing_provenance_and_reports_gap():
    with tempfile.TemporaryDirectory() as d:
        store = ShadowEventStore(Path(d) / "shadow.sqlite")
        result = ingest_central_shadow_result(
            store, {"candidates": [central_record(source_ids=[], timeframe=None)]})
        assert result["normalized_candidates"] == 1
        assert result["persisted_candidates"] == 0
        missing = result["candidate_results"][0]["missing_fields"]
        assert "source_ids" in missing and "timeframe" in missing
        assert result["metadata_missing_counts"]["source_ids"] == 1
        assert store.event_count() == 0
        store.close()


def test_ingest_keeps_four_families_independent_in_coverage_report():
    rows = [central_record(candidate_id="a", family="SCALP"),
            central_record(candidate_id="b", family="SWING"),
            central_record(candidate_id="c", family="MULTI_DAY"),
            central_record(candidate_id="d", family="FUTURE_TURNING_POINT")]
    with tempfile.TemporaryDirectory() as d:
        store = ShadowEventStore(Path(d) / "shadow.sqlite")
        result = ingest_central_shadow_result(store, {"candidates": rows})
        assert result["family_counts"] == {
            "SCALP": 1, "SWING": 1, "MULTI_DAY": 1, "FUTURE_TURNING_POINT": 1}
        assert result["persisted_candidates"] == 4
        store.close()


def test_ingest_hashes_raw_source_bytes_and_does_not_store_payload_bytes_in_event_json():
    raw = b'{"symbol":"EURUSD","close":1.0842}'
    observation = {
        "evidence_id": "bars-raw-1", "source_id": "vendor-bars-v1",
        "source_record_id": "EURUSD-M5-20261219T0955Z",
        "observed_at": "2026-12-19T09:59:00Z",
        "captured_at": "2026-12-19T09:59:01Z",
        "raw_payload": raw,
    }
    with tempfile.TemporaryDirectory() as d:
        store = ShadowEventStore(Path(d) / "shadow.sqlite")
        result = ingest_central_shadow_result(
            store, {"candidates": [central_record(source_observations=[observation])]}
        )
        assert result["source_receipts_persisted"] == 1
        receipt_id = store.db.execute(
            "SELECT receipt_id FROM evidence_receipts"
        ).fetchone()[0]
        from app.research.evidence_receipts import EvidenceReceiptStore
        receipts = EvidenceReceiptStore(store.db)
        assert receipts.verify_content(receipt_id, raw)["matches"] is True
        payload_json = store.db.execute(
            "SELECT payload_json FROM shadow_events"
        ).fetchone()[0]
        assert "raw_payload" not in payload_json
        assert "1.0842" not in payload_json
        store.close()
