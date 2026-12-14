"""Point-in-time dataset manifest primitives for isolated ELIA98 research.

Canonical identity depends on source payload/vintage and policy versions, never retrieval time.
No network ingestion or data-provider credentials are handled here.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Literal, Sequence

RecordKind = Literal["quote", "candle", "dxy", "news"]


@dataclass(frozen=True)
class SourceRecordRef:
    record_id: str
    logical_record_id: str
    kind: RecordKind
    instrument: str
    event_ts_ms: int
    available_ts_ms: int
    source: str
    vintage_id: str
    payload_sha256: str

    def validate(self, *, decision_ts_ms: int) -> None:
        required = (self.record_id, self.logical_record_id, self.instrument,
                    self.source, self.vintage_id)
        if any(not value.strip() for value in required):
            raise ValueError("SOURCE_RECORD_IDENTITY_REQUIRED")
        if self.event_ts_ms < 0 or self.available_ts_ms < 0:
            raise ValueError("NEGATIVE_SOURCE_TIMESTAMP")
        if self.available_ts_ms > decision_ts_ms:
            raise ValueError("FUTURE_INFORMATION_NOT_AVAILABLE_AT_DECISION")
        if self.kind != "news" and self.event_ts_ms > decision_ts_ms:
            raise ValueError("FUTURE_MARKET_OBSERVATION")
        if not re.fullmatch(r"[0-9a-f]{64}", self.payload_sha256):
            raise ValueError("INVALID_PAYLOAD_SHA256")
        if self.kind == "dxy" and self.instrument.upper() != "DXY":
            raise ValueError("DXY_STREAM_INSTRUMENT_MISMATCH")
        if self.kind == "news" and self.instrument.upper() not in {
            "USD", "EUR", "GBP", "GLOBAL"
        }:
            raise ValueError("UNSUPPORTED_NEWS_SCOPE")


@dataclass(frozen=True)
class DatasetManifest:
    decision_ts_ms: int
    asset: str
    horizon: str
    policy_version: str
    data_adapter_version: str
    feature_version: str
    records: Sequence[SourceRecordRef]

    def validate(self) -> None:
        if self.decision_ts_ms <= 0:
            raise ValueError("DECISION_TIMESTAMP_REQUIRED")
        if self.asset not in {"EURUSD", "GBPUSD"}:
            raise ValueError("UNSUPPORTED_RESEARCH_ASSET")
        if self.horizon not in {"SCALP", "SWING", "MULTI_DAY"}:
            raise ValueError("UNSUPPORTED_RESEARCH_HORIZON")
        if not all((self.policy_version, self.data_adapter_version, self.feature_version)):
            raise ValueError("MANIFEST_VERSION_REQUIRED")
        if not self.records:
            raise ValueError("MANIFEST_RECORDS_REQUIRED")
        record_ids = [r.record_id for r in self.records]
        logical_ids = [r.logical_record_id for r in self.records]
        if len(record_ids) != len(set(record_ids)):
            raise ValueError("DUPLICATE_SOURCE_RECORD_ID")
        if len(logical_ids) != len(set(logical_ids)):
            raise ValueError("MULTIPLE_VINTAGES_FOR_LOGICAL_RECORD")
        for record in self.records:
            record.validate(decision_ts_ms=self.decision_ts_ms)

    def canonical_id(self) -> str:
        self.validate()
        body = {
            "decision_ts_ms": self.decision_ts_ms,
            "asset": self.asset,
            "horizon": self.horizon,
            "policy_version": self.policy_version,
            "data_adapter_version": self.data_adapter_version,
            "feature_version": self.feature_version,
            "records": [
                {
                    "record_id": r.record_id,
                    "logical_record_id": r.logical_record_id,
                    "kind": r.kind,
                    "instrument": r.instrument,
                    "event_ts_ms": r.event_ts_ms,
                    "available_ts_ms": r.available_ts_ms,
                    "source": r.source,
                    "vintage_id": r.vintage_id,
                    "payload_sha256": r.payload_sha256,
                }
                for r in sorted(self.records, key=lambda x: (x.kind, x.instrument, x.record_id))
            ],
        }
        encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        return hashlib.sha256(encoded).hexdigest()
