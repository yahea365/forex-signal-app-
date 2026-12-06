"""Bounded, offline CSV quote validator for Step 35.

This module validates historical BID/ASK exports only. It does not create a
market snapshot, connect to a provider, persist quotes, or enable signal scans.
"""
from __future__ import annotations

import csv
import hashlib
import io
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_DATA_ROWS = 100_000
REQUIRED_COLUMNS = ("symbol", "timestamp", "bid", "ask")
_SYMBOLS = {"EURUSD": "EURUSD", "EUR/USD": "EURUSD",
            "GBPUSD": "GBPUSD", "GBP/USD": "GBPUSD"}


class QuoteCsvError(ValueError):
    """Raised when an offline quote CSV violates the documented contract."""


def _timestamp_ms(raw: str, line: int) -> int:
    value = raw.strip()
    if not value:
        raise QuoteCsvError(f"line {line}: timestamp is empty")
    if value.isascii() and value.isdigit():
        # Epoch values in this contract are milliseconds, not seconds.
        ts = int(value)
        if ts < 100_000_000_000 or ts > 99_999_999_999_999:
            raise QuoteCsvError(f"line {line}: epoch timestamp must be milliseconds")
        return ts
    try:
        iso = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
        dt = datetime.fromisoformat(iso)
    except ValueError as exc:
        raise QuoteCsvError(f"line {line}: invalid ISO-8601 timestamp") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise QuoteCsvError(f"line {line}: ISO-8601 timestamp requires an explicit timezone")
    return int(dt.astimezone(timezone.utc).timestamp() * 1000)


def _positive_finite(raw: str, field: str, line: int) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise QuoteCsvError(f"line {line}: {field} must be numeric") from exc
    if not math.isfinite(value) or value <= 0:
        raise QuoteCsvError(f"line {line}: {field} must be finite and positive")
    return value


def validate_quote_csv(path: str | Path) -> dict[str, Any]:
    """Validate one bounded CSV and return audit metadata, never live quotes."""
    file_path = Path(path)
    try:
        size = file_path.stat().st_size
    except OSError as exc:
        raise QuoteCsvError("CSV file cannot be accessed") from exc
    if size == 0:
        raise QuoteCsvError("CSV file is empty")
    if size > MAX_FILE_BYTES:
        raise QuoteCsvError(f"CSV exceeds {MAX_FILE_BYTES} byte limit")

    raw_bytes = file_path.read_bytes()
    if len(raw_bytes) != size:
        raise QuoteCsvError("CSV changed while being read")
    try:
        content = raw_bytes.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise QuoteCsvError("CSV must use UTF-8 encoding") from exc

    try:
        reader = csv.DictReader(io.StringIO(content, newline=""), strict=True)
        headers = reader.fieldnames
        if headers is None:
            raise QuoteCsvError("CSV header is missing")
        normalized_headers = [h.strip().lower() for h in headers]
        if len(normalized_headers) != len(set(normalized_headers)):
            raise QuoteCsvError("CSV contains duplicate column names")
        if set(normalized_headers) != set(REQUIRED_COLUMNS) or len(normalized_headers) != 4:
            raise QuoteCsvError("CSV columns must be exactly: symbol,timestamp,bid,ask")
        # Re-map stripped/lowercased header names without accepting extra columns.
        reader.fieldnames = normalized_headers
        counts = {"EURUSD": 0, "GBPUSD": 0}
        first_ts: int | None = None
        last_ts: int | None = None
        last_by_symbol: dict[str, int] = {}
        rows = 0
        for line, row in enumerate(reader, start=2):
            if row is None or all(v is None or not str(v).strip() for v in row.values()):
                continue
            if None in row or any(v is None for v in row.values()):
                raise QuoteCsvError(f"line {line}: malformed row or field count")
            rows += 1
            if rows > MAX_DATA_ROWS:
                raise QuoteCsvError(f"CSV exceeds {MAX_DATA_ROWS} data-row limit")
            symbol_raw = (row.get("symbol") or "").strip().upper()
            symbol = _SYMBOLS.get(symbol_raw)
            if symbol is None:
                raise QuoteCsvError(f"line {line}: unsupported symbol")
            ts = _timestamp_ms(row.get("timestamp") or "", line)
            bid = _positive_finite(row.get("bid") or "", "bid", line)
            ask = _positive_finite(row.get("ask") or "", "ask", line)
            if ask < bid:
                raise QuoteCsvError(f"line {line}: ask is below bid")
            previous = last_by_symbol.get(symbol)
            if previous is not None and ts <= previous:
                reason = "duplicate" if ts == previous else "out-of-order"
                raise QuoteCsvError(f"line {line}: {reason} timestamp for {symbol}")
            last_by_symbol[symbol] = ts
            first_ts = ts if first_ts is None else min(first_ts, ts)
            last_ts = ts if last_ts is None else max(last_ts, ts)
            counts[symbol] += 1
    except csv.Error as exc:
        raise QuoteCsvError(f"CSV parsing error: {exc}") from exc

    if rows == 0:
        raise QuoteCsvError("CSV contains no quote rows")
    return {
        "status": "VALIDATED_OFFLINE_HISTORICAL_QUOTES",
        "is_live": False,
        "signal_eligible": False,
        "execution_enabled": False,
        "source_file": file_path.name,
        "sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "size_bytes": size,
        "row_count": rows,
        "symbol_counts": counts,
        "first_timestamp_utc_ms": first_ts,
        "last_timestamp_utc_ms": last_ts,
        "timestamp_policy": "explicit_timezone_normalized_to_UTC",
    }
