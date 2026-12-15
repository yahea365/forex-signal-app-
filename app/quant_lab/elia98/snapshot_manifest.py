"""Build an immutable point-in-time manifest from one validated ELIA98 snapshot.

This adapter is deliberately pure: it performs no network calls, mutates no source
snapshot, and does not infer unavailable event times or provider vintages.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from .dataset_manifest import DatasetManifest, SourceRecordRef

_FRAME_MS = {
    "M5": 300_000,
    "M15": 900_000,
    "H1": 3_600_000,
    "H4": 14_400_000,
    "D1": 86_400_000,
}


def _digest(value: Any) -> str:
    payload = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def manifest_from_snapshot(
    snapshot: dict[str, Any], *, asset: str, horizon: str,
    policy_version: str, data_adapter_version: str, feature_version: str,
) -> DatasetManifest:
    """Create a manifest using snapshot receipt time as conservative availability.

    Candle event time is candle close (open timestamp + frame duration), not open.
    Calendar rows without an exact event timestamp are excluded rather than guessed.
    """
    if not isinstance(snapshot, dict):
        raise ValueError("SNAPSHOT_OBJECT_REQUIRED")
    decision_ts = snapshot.get("received_at_ms")
    if not isinstance(decision_ts, int) or isinstance(decision_ts, bool) or decision_ts <= 0:
        raise ValueError("SNAPSHOT_RECEIVED_AT_REQUIRED")
    provider = str(snapshot.get("provider") or "").strip()
    if not provider:
        raise ValueError("SNAPSHOT_PROVIDER_REQUIRED")
    records: list[SourceRecordRef] = []

    quotes = snapshot.get("quotes") if isinstance(snapshot.get("quotes"), dict) else {}
    for symbol, quote in sorted(quotes.items()):
        if not isinstance(quote, dict):
            continue
        event_ts = quote.get("ts")
        if not isinstance(event_ts, int) or isinstance(event_ts, bool):
            continue
        payload_hash = _digest(quote)
        logical = f"quote:{symbol}:{event_ts}"
        records.append(SourceRecordRef(
            record_id=f"{logical}:{payload_hash[:16]}",
            logical_record_id=logical, kind="quote", instrument=str(symbol),
            event_ts_ms=event_ts, available_ts_ms=decision_ts,
            source=str(quote.get("source") or provider),
            vintage_id=payload_hash, payload_sha256=payload_hash,
        ))

    bars_root = snapshot.get("bars") if isinstance(snapshot.get("bars"), dict) else {}
    for symbol, frames in sorted(bars_root.items()):
        if not isinstance(frames, dict):
            continue
        for frame, rows in sorted(frames.items()):
            duration = _FRAME_MS.get(str(frame).upper())
            if duration is None or not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                open_ts = row.get("ts")
                if not isinstance(open_ts, int) or isinstance(open_ts, bool):
                    continue
                event_ts = open_ts + duration
                payload_hash = _digest(row)
                logical = f"candle:{symbol}:{frame}:{event_ts}"
                records.append(SourceRecordRef(
                    record_id=f"{logical}:{payload_hash[:16]}",
                    logical_record_id=logical, kind="candle",
                    instrument=f"{symbol}:{frame}", event_ts_ms=event_ts,
                    available_ts_ms=decision_ts,
                    source=str(row.get("source") or provider),
                    vintage_id=payload_hash, payload_sha256=payload_hash,
                ))

    dxy = snapshot.get("dxy") if isinstance(snapshot.get("dxy"), dict) else {}
    dxy_ts = dxy.get("ts")
    if isinstance(dxy_ts, int) and not isinstance(dxy_ts, bool):
        payload_hash = _digest(dxy)
        logical = f"dxy:DXY:{dxy_ts}"
        records.append(SourceRecordRef(
            record_id=f"{logical}:{payload_hash[:16]}",
            logical_record_id=logical, kind="dxy", instrument="DXY",
            event_ts_ms=dxy_ts, available_ts_ms=decision_ts,
            source=str(dxy.get("source") or provider),
            vintage_id=payload_hash, payload_sha256=payload_hash,
        ))
    dxy_bars = dxy.get("bars") if isinstance(dxy.get("bars"), list) else dxy.get("candles")
    if isinstance(dxy_bars, list):
        for row in dxy_bars:
            if not isinstance(row, dict):
                continue
            open_ts = row.get("ts")
            if not isinstance(open_ts, int) or isinstance(open_ts, bool):
                continue
            event_ts = open_ts + _FRAME_MS["H1"]
            payload_hash = _digest(row)
            logical = f"candle:DXY:H1:{event_ts}"
            records.append(SourceRecordRef(
                record_id=f"{logical}:{payload_hash[:16]}",
                logical_record_id=logical, kind="candle", instrument="DXY:H1",
                event_ts_ms=event_ts, available_ts_ms=decision_ts,
                source=str(row.get("source") or dxy.get("source") or provider),
                vintage_id=payload_hash, payload_sha256=payload_hash,
            ))

    news = snapshot.get("news") if isinstance(snapshot.get("news"), dict) else {}
    events = news.get("events") if isinstance(news.get("events"), list) else []
    for event in events:
        if not isinstance(event, dict):
            continue
        event_ts = event.get("event_at_ms")
        currency = str(event.get("currency") or "").upper()
        if not isinstance(event_ts, int) or isinstance(event_ts, bool):
            continue
        if currency not in {"USD", "EUR", "GBP", "GLOBAL"}:
            continue
        payload_hash = _digest(event)
        event_id = str(event.get("id") or payload_hash[:24])
        logical = f"news:{currency}:{event_id}"
        records.append(SourceRecordRef(
            record_id=f"{logical}:{payload_hash[:16]}",
            logical_record_id=logical, kind="news", instrument=currency,
            event_ts_ms=event_ts, available_ts_ms=decision_ts,
            source=str(event.get("source") or provider),
            vintage_id=payload_hash, payload_sha256=payload_hash,
        ))

    manifest = DatasetManifest(
        decision_ts_ms=decision_ts, asset=asset, horizon=horizon,
        policy_version=policy_version, data_adapter_version=data_adapter_version,
        feature_version=feature_version, records=tuple(records),
    )
    manifest.validate()
    return manifest
