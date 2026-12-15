"""Point-in-time dataset manifest primitives for isolated ELIA98 research.

Canonical identity depends on source payload/vintage and policy versions, never retrieval time.
No network ingestion or data-provider credentials are handled here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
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
class ArchiveDayRef:
    """Identity of one requested historical archive day."""
    symbol: str
    archive_date_utc: str
    archive_url: str
    http_status: int
    archive_status: Literal["DOWNLOADED", "EMPTY", "NOT_FOUND"]
    retrieved_at_ms: int
    payload_sha256: str | None = None

    def validate(self) -> None:
        if self.symbol not in {"EURUSD", "GBPUSD"}:
            raise ValueError("UNSUPPORTED_ARCHIVE_SYMBOL")
        try:
            date.fromisoformat(self.archive_date_utc)
        except (TypeError, ValueError):
            raise ValueError("INVALID_ARCHIVE_DATE_UTC")
        if not self.archive_url.strip():
            raise ValueError("ARCHIVE_URL_REQUIRED")
        if self.retrieved_at_ms <= 0:
            raise ValueError("ARCHIVE_RETRIEVAL_TIME_REQUIRED")
        if self.archive_status == "DOWNLOADED":
            if self.http_status != 200 or not self.payload_sha256 or not re.fullmatch(r"[0-9a-f]{64}", self.payload_sha256):
                raise ValueError("INVALID_DOWNLOADED_ARCHIVE_IDENTITY")
        elif self.archive_status == "EMPTY":
            if self.http_status != 200 or self.payload_sha256 != hashlib.sha256(b"").hexdigest():
                raise ValueError("INVALID_EMPTY_ARCHIVE_IDENTITY")
        elif self.archive_status == "NOT_FOUND":
            if self.http_status not in {404, 410} or self.payload_sha256 is not None:
                raise ValueError("INVALID_MISSING_ARCHIVE_IDENTITY")
        else:
            raise ValueError("UNSUPPORTED_ARCHIVE_STATUS")


@dataclass(frozen=True)
class DatasetManifest:
    decision_ts_ms: int
    asset: str
    horizon: str
    policy_version: str
    data_adapter_version: str
    feature_version: str
    records: Sequence[SourceRecordRef]
    archive_days: Sequence[ArchiveDayRef] = field(default_factory=tuple)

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
        archive_keys = [(row.symbol, row.archive_date_utc) for row in self.archive_days]
        if len(archive_keys) != len(set(archive_keys)):
            raise ValueError("DUPLICATE_ARCHIVE_DAY")
        for archive_day in self.archive_days:
            archive_day.validate()

    def canonical_id(self) -> str:
        self.validate()
        body = {
            "decision_ts_ms": self.decision_ts_ms,
            "asset": self.asset,
            "horizon": self.horizon,
            "policy_version": self.policy_version,
            "data_adapter_version": self.data_adapter_version,
            "feature_version": self.feature_version,
            "archive_days": [
                {
                    "symbol": row.symbol,
                    "archive_date_utc": row.archive_date_utc,
                    "archive_url": row.archive_url,
                    "http_status": row.http_status,
                    "archive_status": row.archive_status,
                    "payload_sha256": row.payload_sha256,
                }
                for row in sorted(self.archive_days, key=lambda x: (x.symbol, x.archive_date_utc))
            ],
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


def archive_day_refs_from_rows(rows: Sequence[dict]) -> tuple[ArchiveDayRef, ...]:
    """Convert iter_dukascopy_archive_days rows into validated manifest refs."""
    refs = []
    for row in rows:
        refs.append(ArchiveDayRef(
            symbol=str(row["symbol"]).upper(),
            archive_date_utc=str(row["archive_date_utc"]),
            archive_url=str(row["archive_url"]),
            http_status=int(row["http_status"]),
            archive_status=str(row["archive_status"]),
            retrieved_at_ms=int(row["retrieved_at_ms"]),
            payload_sha256=row.get("payload_sha256"),
        ))
    result = tuple(refs)
    keys = [(item.symbol, item.archive_date_utc) for item in result]
    if len(keys) != len(set(keys)):
        raise ValueError("DUPLICATE_ARCHIVE_DAY")
    for item in result:
        item.validate()
    return result


def build_archive_coverage_report(
    rows: Sequence[dict],
    *,
    symbols: Sequence[str],
    start_date_utc: str,
    end_date_utc: str,
) -> dict:
    """Check that every requested symbol/day has an explicit archive result.

    This proves ledger coverage only. NOT_FOUND and EMPTY days remain visible
    and do not count as market observations or as a complete usable tick sample.
    """
    try:
        start = date.fromisoformat(start_date_utc)
        end = date.fromisoformat(end_date_utc)
    except (TypeError, ValueError):
        raise ValueError("INVALID_ARCHIVE_COVERAGE_DATE")
    if end < start:
        raise ValueError("INVALID_ARCHIVE_COVERAGE_RANGE")
    selected = tuple(str(symbol).upper() for symbol in symbols)
    if not selected or len(selected) != len(set(selected)) or any(
        symbol not in {"EURUSD", "GBPUSD"} for symbol in selected
    ):
        raise ValueError("INVALID_ARCHIVE_COVERAGE_SYMBOLS")
    expected_dates = []
    current = start
    while current <= end:
        expected_dates.append(current.isoformat())
        current = date.fromordinal(current.toordinal() + 1)
    expected = {(symbol, day) for symbol in selected for day in expected_dates}
    refs = archive_day_refs_from_rows(rows)
    actual = {(row.symbol, row.archive_date_utc) for row in refs}
    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    if unexpected:
        raise ValueError("UNEXPECTED_ARCHIVE_DAY")
    counts = {
        status: sum(1 for row in refs if row.archive_status == status)
        for status in ("DOWNLOADED", "EMPTY", "NOT_FOUND")
    }
    return {
        "start_date_utc": start.isoformat(),
        "end_date_utc": end.isoformat(),
        "symbols": list(selected),
        "expected_day_count": len(expected),
        "accounted_day_count": len(actual),
        "missing_entries": [{"symbol": symbol, "date": day} for symbol, day in missing],
        "status_counts": counts,
        "ledger_coverage_accounted": not missing,
        "usable_tick_data_complete": False,
    }
