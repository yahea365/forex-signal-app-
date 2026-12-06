"""Step 133: row-isolated offline CSV importer for immutable QuoteRecord evidence.

This importer is deliberately offline. Accepted rows are normalized for review;
they are NOT live market data, signal inputs, or execution instructions.
"""
from __future__ import annotations
import csv, hashlib, io, math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 100_000
SYMBOLS = {"EURUSD": "EUR/USD", "EUR/USD": "EUR/USD", "GBPUSD": "GBP/USD", "GBP/USD": "GBP/USD"}
REQUIRED = {"symbol", "source_timestamp", "received_timestamp", "bid", "ask", "provider"}
OPTIONAL = {"provider_symbol"}


def _ts(value: str) -> int:
    value = str(value or "").strip()
    if not value:
        raise ValueError("timestamp_empty")
    if value.isascii() and value.isdigit():
        n = int(value)
        if not 100_000_000_000 <= n <= 99_999_999_999_999:
            raise ValueError("epoch_must_be_milliseconds")
        return n
    try:
        dt = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value)
    except ValueError as exc:
        raise ValueError("invalid_iso8601") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("timezone_required")
    return int(dt.astimezone(timezone.utc).timestamp() * 1000)


def _price(value: str, field: str) -> float:
    try: n = float(value)
    except (TypeError, ValueError) as exc: raise ValueError(f"{field}_not_numeric") from exc
    if not math.isfinite(n) or n <= 0: raise ValueError(f"{field}_not_positive_finite")
    return n


def import_quote_csv(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    raw = p.read_bytes()
    if not raw: raise ValueError("empty_file")
    if len(raw) > MAX_BYTES: raise ValueError("file_too_large")
    try: content = raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc: raise ValueError("utf8_required") from exc
    reader = csv.DictReader(io.StringIO(content, newline=""), strict=True)
    if not reader.fieldnames: raise ValueError("header_missing")
    headers = [str(x).strip().lower() for x in reader.fieldnames]
    if len(headers) != len(set(headers)): raise ValueError("duplicate_headers")
    if not REQUIRED.issubset(set(headers)) or not set(headers).issubset(REQUIRED | OPTIONAL): raise ValueError("required_columns_mismatch")
    reader.fieldnames = headers
    accepted, quarantine, seen, last_by_symbol = [], [], set(), {}
    for line, row in enumerate(reader, 2):
        if line - 1 > MAX_ROWS: raise ValueError("row_limit_exceeded")
        if row is None or None in row or any(v is None for v in row.values()):
            quarantine.append({"line": line, "reason": "malformed_field_count"}); continue
        try:
            sym_raw = (row["symbol"] or "").strip().upper()
            symbol = SYMBOLS.get(sym_raw)
            if not symbol: raise ValueError("unsupported_symbol")
            provider = (row["provider"] or "").strip()
            if not provider or len(provider) > 80: raise ValueError("provider_metadata_invalid")
            src, recv = _ts(row["source_timestamp"]), _ts(row["received_timestamp"])
            if recv < src: raise ValueError("received_before_source")
            bid, ask = _price(row["bid"], "bid"), _price(row["ask"], "ask")
            if ask < bid: raise ValueError("ask_below_bid")
            if symbol in last_by_symbol and src <= last_by_symbol[symbol]:
                raise ValueError("duplicate_timestamp" if src == last_by_symbol[symbol] else "out_of_order_timestamp")
            key = (symbol, src, bid, ask, provider)
            if key in seen: raise ValueError("duplicate_quote")
            seen.add(key); last_by_symbol[symbol] = src
            accepted.append({"schema_version": 1, "symbol": symbol,
                "source_timestamp_ms": src, "received_timestamp_ms": recv,
                "bid": bid, "ask": ask, "spread": round(ask-bid, 10),
                "provider": provider, "provider_symbol": (row.get("provider_symbol") or "").strip() or None,
                "evidence_type": "OFFLINE_IMPORTED_HISTORICAL", "is_live": False,
                "signal_eligible": False, "execution_enabled": False})
        except ValueError as exc:
            quarantine.append({"line": line, "reason": str(exc)})
    return {"status": "IMPORTED_OFFLINE_WITH_QUARANTINE", "is_live": False,
        "signal_eligible": False, "execution_enabled": False,
        "source_file": p.name, "sha256": hashlib.sha256(raw).hexdigest(),
        "rows_accepted": len(accepted), "rows_quarantined": len(quarantine),
        "accepted": accepted, "quarantine": quarantine,
        "symbol_counts": {s: sum(1 for x in accepted if x["symbol"] == s) for s in ("EUR/USD", "GBP/USD")}}
