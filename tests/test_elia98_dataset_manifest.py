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
