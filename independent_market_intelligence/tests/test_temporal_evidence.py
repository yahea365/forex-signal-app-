from app.research.temporal_evidence import (
    audit_temporal_evidence, build_temporal_evidence_manifest,
)


def manifest(observed_at="2026-12-19T09:59:00Z"):
    return {
        "snapshot_time": "2026-12-19T10:00:00Z",
        "records": [{
            "evidence_id": "ev-1",
            "source_id": "market-feed-v1",
            "observed_at": observed_at,
        }],
    }


def test_temporal_audit_accepts_timezone_aware_evidence_at_or_before_snapshot():
    assert audit_temporal_evidence(manifest())["passed"] is True
    assert audit_temporal_evidence(manifest("2026-12-19T10:00:00Z"))["passed"] is True


def test_temporal_audit_rejects_future_lookahead_evidence():
    result = audit_temporal_evidence(manifest("2026-12-19T10:00:01Z"))
    assert result["passed"] is False
    assert result["lookahead_detected"] is True
    assert "LOOKAHEAD_EVIDENCE:ev-1" in result["reason_codes"]


def test_temporal_audit_fails_closed_for_missing_or_timezone_naive_timestamps():
    assert "TEMPORAL_MANIFEST_MISSING" in audit_temporal_evidence(None)["reason_codes"]
    result = audit_temporal_evidence({
        "snapshot_time": "2026-12-19T10:00:00",
        "records": [{"evidence_id": "ev-1", "source_id": "feed",
                     "observed_at": "2026-12-19T09:59:00Z"}],
    })
    assert result["passed"] is False
    assert "INVALID_OR_TIMEZONE_NAIVE_SNAPSHOT_TIME" in result["reason_codes"]


def test_temporal_audit_rejects_duplicate_evidence_ids():
    data = manifest()
    data["records"].append(dict(data["records"][0]))
    result = audit_temporal_evidence(data)
    assert result["passed"] is False
    assert "DUPLICATE_EVIDENCE_ID:ev-1" in result["reason_codes"]


def test_manifest_builder_uses_only_explicit_source_observation_timestamps():
    source_rows = [{
        "evidence_id": "bars-20261219-001",
        "source_id": "vendor-bars-v1",
        "observed_at": "2026-12-19T09:59:30Z",
    }]
    built = build_temporal_evidence_manifest("2026-12-19T10:00:00Z", source_rows)
    assert built["records"] == source_rows
    assert audit_temporal_evidence(built)["passed"] is True


def test_manifest_builder_does_not_invent_observation_time_from_snapshot_time():
    built = build_temporal_evidence_manifest(
        "2026-12-19T10:00:00Z", [{"evidence_id": "bars-1", "source_id": "feed"}]
    )
    result = audit_temporal_evidence(built)
    assert result["passed"] is False
    assert "INCOMPLETE_TEMPORAL_PROVENANCE:0" in result["reason_codes"]
