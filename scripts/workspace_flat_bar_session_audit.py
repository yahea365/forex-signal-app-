#!/usr/bin/env python3
"""Session-aware flat-quote classification; immutable inputs, diagnostics only."""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import workspace_four_family_lab as lab
from workspace_fx_session_calendar import is_weekly_fx_closed

OUT = ROOT / "research-artifacts" / "flat_bar_session_audit.json"

def is_flat(row: dict) -> bool:
    return row["open"] == row["high"] == row["low"] == row["close"]

def classify_pair(bid: dict, ask: dict) -> str:
    """Classify a matched quote pair without modifying either source row."""
    if bid.get("ts") != ask.get("ts"):
        raise ValueError("bid and ask timestamps must match")
    closed = is_weekly_fx_closed(bid["ts"])
    bid_flat, ask_flat = is_flat(bid), is_flat(ask)
    if closed:
        return "WEEKLY_CLOSED_BOTH_FLAT" if bid_flat and ask_flat else (
            "WEEKLY_CLOSED_ONE_SIDE_FLAT" if bid_flat or ask_flat else "WEEKLY_CLOSED_NEITHER_FLAT"
        )
    if bid_flat and ask_flat:
        return "OPEN_BOTH_SIDES_FLAT"
    if bid_flat:
        return "OPEN_BID_ONLY_FLAT"
    if ask_flat:
        return "OPEN_ASK_ONLY_FLAT"
    return "OPEN_NEITHER_FLAT"

def source_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def audit_symbol(symbol: str, bid_rows: list[dict], ask_rows: list[dict], bid_path: Path, ask_path: Path) -> dict:
    bid_map = {row["ts"]: row for row in bid_rows}
    ask_map = {row["ts"]: row for row in ask_rows}
    common = sorted(set(bid_map) & set(ask_map))
    counts: Counter[str] = Counter()
    runs: Counter[str] = Counter()
    longest: dict[str, int] = {}
    active_category = None
    active_length = 0
    previous_ts = None

    for ts in common:
        category = classify_pair(bid_map[ts], ask_map[ts])
        counts[category] += 1
        if previous_ts is None or ts - previous_ts != 900_000 or category != active_category:
            if active_category is not None and active_length:
                runs[active_category] += 1
                longest[active_category] = max(longest.get(active_category, 0), active_length)
            active_category, active_length = category, 1
        else:
            active_length += 1
        previous_ts = ts

    if active_category is not None and active_length:
        runs[active_category] += 1
        longest[active_category] = max(longest.get(active_category, 0), active_length)

    total = len(common)
    closed = sum(counts[k] for k in (
        "WEEKLY_CLOSED_BOTH_FLAT", "WEEKLY_CLOSED_ONE_SIDE_FLAT", "WEEKLY_CLOSED_NEITHER_FLAT"
    ))
    open_rows = total - closed
    return {
        "status": "DIAGNOSTIC_ONLY",
        "matched_rows": total,
        "unmatched_bid_rows": len(set(bid_map) - set(ask_map)),
        "unmatched_ask_rows": len(set(ask_map) - set(bid_map)),
        "weekly_closed_rows": closed,
        "open_session_rows": open_rows,
        "classification_counts": dict(sorted(counts.items())),
        "classification_share_of_matched": {
            key: value / total if total else None for key, value in sorted(counts.items())
        },
        "consecutive_15m_run_counts": dict(sorted(runs.items())),
        "longest_consecutive_15m_runs": dict(sorted(longest.items())),
        "source_files": {
            "bid": {"name": bid_path.name, "sha256": source_sha256(bid_path)},
            "ask": {"name": ask_path.name, "sha256": source_sha256(ask_path)},
        },
        "interpretation": (
            "Weekly closure is a conventional New York Friday 17:00 to Sunday 17:00 mask. "
            "Open-session flat quotes are not automatically errors; this audit only classifies them. "
            "Broker-specific daily breaks, holidays and unscheduled feed outages remain unresolved."
        ),
    }

def run() -> dict:
    report = {
        "schema_version": "1.0",
        "research_only": True,
        "execution_enabled": False,
        "raw_inputs_mutated": False,
        "purpose": "Separate both-side, one-side and non-flat bid/ask rows inside and outside the conventional weekly FX closure.",
        "symbols": {},
    }
    for symbol, (bid_name, ask_name, _pip) in lab.PAIRS.items():
        bid_path, ask_path = lab.HISTORY / bid_name, lab.HISTORY / ask_name
        if not bid_path.exists() or not ask_path.exists():
            report["symbols"][symbol] = {"status": "MISSING_SOURCE"}
            continue
        bid_rows, ask_rows = lab.read_csv(bid_path), lab.read_csv(ask_path)
        report["symbols"][symbol] = audit_symbol(symbol, bid_rows, ask_rows, bid_path, ask_path)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({
        "status": "COMPLETED_DIAGNOSTIC_ONLY",
        "symbols": list(report["symbols"]),
        "output": str(OUT),
        "raw_inputs_mutated": False,
    }, ensure_ascii=False, indent=2))
    return report

if __name__ == "__main__":
    run()
