import pytest

from app.quant_lab.elia98.dataset_manifest import DatasetManifest, SourceRecordRef


def rec(record_id="q1", *, kind="quote", instrument="EURUSD",
        event=900, available=950, vintage="v1", payload="a" * 64):
    return SourceRecordRef(
        record_id=record_id, logical_record_id=record_id, kind=kind,
        instrument=instrument, event_ts_ms=event, available_ts_ms=available,
        source="provider", vintage_id=vintage, payload_sha256=payload,
    )


def manifest(records):
    return DatasetManifest(
        decision_ts_ms=1000, asset="EURUSD", horizon="SCALP",
        policy_version="p1", data_adapter_version="d1",
        feature_version="f1", records=records,
    )


def test_canonical_identity_is_order_independent():
    a, b = rec("a"), rec("b", event=910, available=960)
    assert manifest([a, b]).canonical_id() == manifest([b, a]).canonical_id()


def test_future_market_observation_is_rejected():
    with pytest.raises(ValueError, match="FUTURE_MARKET_OBSERVATION"):
        manifest([rec(event=1001, available=999)]).validate()


def test_late_available_record_is_rejected():
    with pytest.raises(ValueError, match="FUTURE_INFORMATION_NOT_AVAILABLE_AT_DECISION"):
        manifest([rec(event=900, available=1001)]).validate()


def test_future_news_event_is_allowed_only_if_known_at_decision():
    news = rec("news1", kind="news", instrument="USD", event=5000, available=800)
    assert len(manifest([news]).canonical_id()) == 64


def test_two_vintages_for_same_logical_record_are_rejected():
    a = rec("r1")
    b = SourceRecordRef(
        record_id="r2", logical_record_id="r1", kind="quote",
        instrument="EURUSD", event_ts_ms=900, available_ts_ms=980,
        source="provider", vintage_id="v2", payload_sha256="b" * 64,
    )
    with pytest.raises(ValueError, match="MULTIPLE_VINTAGES_FOR_LOGICAL_RECORD"):
        manifest([a, b]).validate()


def test_payload_hash_must_be_sha256_hex():
    with pytest.raises(ValueError, match="INVALID_PAYLOAD_SHA256"):
        manifest([rec(payload="not-a-hash")]).validate()


def test_dxy_kind_requires_dxy_instrument():
    with pytest.raises(ValueError, match="DXY_STREAM_INSTRUMENT_MISMATCH"):
        manifest([rec(kind="dxy", instrument="EURUSD")]).validate()


def test_empty_manifest_is_rejected():
    with pytest.raises(ValueError, match="MANIFEST_RECORDS_REQUIRED"):
        manifest([]).validate()


def test_archive_day_ledger_is_part_of_canonical_identity_and_ignores_retrieval_time():
    from app.quant_lab.elia98.dataset_manifest import ArchiveDayRef
    base = manifest([rec()])
    def with_archive(retrieved):
        return DatasetManifest(
            decision_ts_ms=base.decision_ts_ms, asset=base.asset, horizon=base.horizon,
            policy_version=base.policy_version, data_adapter_version=base.data_adapter_version,
            feature_version=base.feature_version, records=base.records,
            archive_days=[ArchiveDayRef(
                symbol="EURUSD", archive_date_utc="2026-01-03",
                archive_url="https://data.example/EURUSD/2026-00-03_ticks.bi5",
                http_status=200, archive_status="DOWNLOADED",
                retrieved_at_ms=retrieved, payload_sha256="b" * 64,
            )],
        )
    assert base.canonical_id() != with_archive(500).canonical_id()
    assert with_archive(500).canonical_id() == with_archive(900).canonical_id()


def test_not_found_archive_day_is_explicitly_included_in_manifest():
    from app.quant_lab.elia98.dataset_manifest import ArchiveDayRef
    base = manifest([rec()])
    missing = ArchiveDayRef(
        symbol="GBPUSD", archive_date_utc="2026-01-02",
        archive_url="https://data.example/GBPUSD/2026-00-02_ticks.bi5",
        http_status=404, archive_status="NOT_FOUND", retrieved_at_ms=700,
    )
    m = DatasetManifest(
        decision_ts_ms=base.decision_ts_ms, asset=base.asset, horizon=base.horizon,
        policy_version=base.policy_version, data_adapter_version=base.data_adapter_version,
        feature_version=base.feature_version, records=base.records, archive_days=[missing],
    )
    assert len(m.canonical_id()) == 64


def test_duplicate_archive_day_is_rejected():
    from app.quant_lab.elia98.dataset_manifest import ArchiveDayRef
    base = manifest([rec()])
    row = ArchiveDayRef(
        symbol="EURUSD", archive_date_utc="2026-01-03",
        archive_url="https://data.example/EURUSD/2026-00-03_ticks.bi5",
        http_status=404, archive_status="NOT_FOUND", retrieved_at_ms=700,
    )
    m = DatasetManifest(
        decision_ts_ms=base.decision_ts_ms, asset=base.asset, horizon=base.horizon,
        policy_version=base.policy_version, data_adapter_version=base.data_adapter_version,
        feature_version=base.feature_version, records=base.records, archive_days=[row, row],
    )
    with pytest.raises(ValueError, match="DUPLICATE_ARCHIVE_DAY"):
        m.validate()


def test_archive_day_rows_convert_directly_into_manifest_refs():
    from app.quant_lab.elia98.dataset_manifest import archive_day_refs_from_rows
    rows = [{
        "symbol": "EURUSD", "archive_date_utc": "2026-01-03",
        "archive_url": "https://data.example/EURUSD/2026-00-03_ticks.bi5",
        "http_status": 200, "archive_status": "DOWNLOADED",
        "retrieved_at_ms": 1234, "payload_sha256": "d" * 64,
        "ticks": [], "eligible_tick_count": 0,
    }]
    refs = archive_day_refs_from_rows(rows)
    assert len(refs) == 1
    assert refs[0].payload_sha256 == "d" * 64
    assert refs[0].archive_status == "DOWNLOADED"


def test_archive_day_rows_reject_unknown_status():
    from app.quant_lab.elia98.dataset_manifest import archive_day_refs_from_rows
    rows = [{
        "symbol": "EURUSD", "archive_date_utc": "2026-01-03",
        "archive_url": "https://data.example/file.bi5",
        "http_status": 200, "archive_status": "NO_ELIGIBLE_TICKS",
        "retrieved_at_ms": 1234, "payload_sha256": "d" * 64,
    }]
    with pytest.raises(ValueError, match="UNSUPPORTED_ARCHIVE_STATUS"):
        archive_day_refs_from_rows(rows)


def test_archive_coverage_report_accounts_for_each_requested_symbol_day():
    from app.quant_lab.elia98.dataset_manifest import build_archive_coverage_report
    rows = []
    for symbol, day, status, code, digest in [
        ("EURUSD", "2026-01-02", "NOT_FOUND", 404, None),
        ("EURUSD", "2026-01-03", "DOWNLOADED", 200, "a" * 64),
        ("GBPUSD", "2026-01-02", "EMPTY", 200, __import__("hashlib").sha256(b"").hexdigest()),
        ("GBPUSD", "2026-01-03", "DOWNLOADED", 200, "b" * 64),
    ]:
        rows.append({
            "symbol": symbol, "archive_date_utc": day,
            "archive_url": f"https://data.example/{symbol}/{day}.bi5",
            "http_status": code, "archive_status": status,
            "retrieved_at_ms": 1000, "payload_sha256": digest,
        })
    report = build_archive_coverage_report(
        rows, symbols=("EURUSD", "GBPUSD"),
        start_date_utc="2026-01-02", end_date_utc="2026-01-03",
    )
    assert report["expected_day_count"] == 4
    assert report["accounted_day_count"] == 4
    assert report["ledger_coverage_accounted"] is True
    assert report["status_counts"] == {"DOWNLOADED": 2, "EMPTY": 1, "NOT_FOUND": 1}
    assert report["usable_tick_data_complete"] is False


def test_archive_coverage_report_exposes_missing_symbol_day():
    from app.quant_lab.elia98.dataset_manifest import build_archive_coverage_report
    row = {
        "symbol": "EURUSD", "archive_date_utc": "2026-01-02",
        "archive_url": "https://data.example/EURUSD/2026-01-02.bi5",
        "http_status": 404, "archive_status": "NOT_FOUND",
        "retrieved_at_ms": 1000, "payload_sha256": None,
    }
    report = build_archive_coverage_report(
        [row], symbols=("EURUSD", "GBPUSD"),
        start_date_utc="2026-01-02", end_date_utc="2026-01-02",
    )
    assert report["ledger_coverage_accounted"] is False
    assert report["missing_entries"] == [{"symbol": "GBPUSD", "date": "2026-01-02"}]


def test_archive_coverage_rejects_unexpected_extra_day():
    from app.quant_lab.elia98.dataset_manifest import build_archive_coverage_report
    row = {
        "symbol": "EURUSD", "archive_date_utc": "2026-01-03",
        "archive_url": "https://data.example/EURUSD/2026-01-03.bi5",
        "http_status": 404, "archive_status": "NOT_FOUND",
        "retrieved_at_ms": 1000, "payload_sha256": None,
    }
    with pytest.raises(ValueError, match="UNEXPECTED_ARCHIVE_DAY"):
        build_archive_coverage_report(
            [row], symbols=("EURUSD",),
            start_date_utc="2026-01-02", end_date_utc="2026-01-02",
        )
