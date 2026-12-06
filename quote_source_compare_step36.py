"""Offline, one-to-one comparison of two historical BID/ASK CSV exports.

No network access, interpolation, live-feed assertion, signal generation or
trade execution is performed by this module.
"""
from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path
from typing import Any

from csv_quote_ingest_step35 import QuoteCsvError, _timestamp_ms, validate_quote_csv

MAX_TOLERANCE_MS = 60_000
PIP_SIZE = {"EURUSD": Decimal("0.0001"), "GBPUSD": Decimal("0.0001")}


def _load_rows(path: str | Path) -> dict[str, list[dict[str, Any]]]:
    # Reuse the complete bounded CSV contract before reading values for comparison.
    validate_quote_csv(path)
    result: dict[str, list[dict[str, Any]]] = {"EURUSD": [], "GBPUSD": []}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        reader.fieldnames = [name.strip().lower() for name in (reader.fieldnames or [])]
        for line, row in enumerate(reader, start=2):
            if not row or all(v is None or not str(v).strip() for v in row.values()):
                continue
            symbol_raw = row["symbol"].strip().upper()
            symbol = {"EUR/USD": "EURUSD", "GBP/USD": "GBPUSD"}.get(symbol_raw, symbol_raw)
            result[symbol].append({
                "ts": _timestamp_ms(row["timestamp"], line),
                "bid": Decimal(row["bid"].strip()),
                "ask": Decimal(row["ask"].strip()),
            })
    return result


def compare_quote_csvs(reference_path: str | Path, broker_path: str | Path,
                       *, tolerance_ms: int = 0) -> dict[str, Any]:
    """Compare historical quote files with exact matching by default.

    A positive tolerance must be explicitly supplied (maximum 60 seconds).
    Matching is monotonic and one-to-one; unmatched quotes are reported, never
    filled or interpolated. The result is audit-only and never signal-eligible.
    """
    if isinstance(tolerance_ms, bool) or not isinstance(tolerance_ms, int):
        raise ValueError("tolerance_ms must be an integer")
    if tolerance_ms < 0 or tolerance_ms > MAX_TOLERANCE_MS:
        raise ValueError(f"tolerance_ms must be between 0 and {MAX_TOLERANCE_MS}")

    reference_meta = validate_quote_csv(reference_path)
    broker_meta = validate_quote_csv(broker_path)
    reference = _load_rows(reference_path)
    broker = _load_rows(broker_path)
    report: dict[str, Any] = {
        "status": "OFFLINE_HISTORICAL_COMPARISON",
        "is_live": False, "signal_eligible": False, "execution_enabled": False,
        "interpolation_used": False, "tolerance_ms": tolerance_ms,
        "reference_sha256": reference_meta["sha256"],
        "broker_sha256": broker_meta["sha256"],
        "symbols": {},
    }

    for symbol in ("EURUSD", "GBPUSD"):
        left, right = reference[symbol], broker[symbol]
        i = j = matched = 0
        abs_mid_diffs: list[Decimal] = []
        abs_spread_diffs: list[Decimal] = []
        time_diffs: list[int] = []
        while i < len(left) and j < len(right):
            delta = right[j]["ts"] - left[i]["ts"]
            if abs(delta) <= tolerance_ms:
                ref, brk = left[i], right[j]
                ref_mid = (ref["bid"] + ref["ask"]) / 2
                brk_mid = (brk["bid"] + brk["ask"]) / 2
                ref_spread = ref["ask"] - ref["bid"]
                brk_spread = brk["ask"] - brk["bid"]
                abs_mid_diffs.append(abs(brk_mid - ref_mid) / PIP_SIZE[symbol])
                abs_spread_diffs.append(abs(brk_spread - ref_spread) / PIP_SIZE[symbol])
                time_diffs.append(abs(delta))
                matched += 1
                i += 1
                j += 1
            elif delta > 0:
                i += 1  # reference quote has no broker counterpart
            else:
                j += 1  # broker quote has no reference counterpart
        # Pointer positions include matched and skipped rows; every non-match is counted.
        ref_unmatched = len(left) - matched
        broker_unmatched = len(right) - matched
        report["symbols"][symbol] = {
            "reference_rows": len(left), "broker_rows": len(right),
            "matched_rows": matched,
            "reference_unmatched_rows": ref_unmatched,
            "broker_unmatched_rows": broker_unmatched,
            "mean_abs_mid_difference_pips": (
                float(sum(abs_mid_diffs) / len(abs_mid_diffs)) if matched else None
            ),
            "max_abs_mid_difference_pips": float(max(abs_mid_diffs)) if matched else None,
            "mean_abs_spread_difference_pips": (
                float(sum(abs_spread_diffs) / len(abs_spread_diffs)) if matched else None
            ),
            "max_abs_time_difference_ms": max(time_diffs) if matched else None,
        }
    report["comparison_complete"] = True
    report["interpretation"] = (
        "Historical files compared only; source authenticity and live broker parity are not established."
    )
    return report
