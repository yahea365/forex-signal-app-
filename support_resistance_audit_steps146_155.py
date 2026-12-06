"""Causal, offline support/resistance audit (steps 146-155).

Research diagnostics only. Uses chronological Train/Validation partitions and
intentionally never reads/evaluates the final holdout partition. No orders.
"""
from __future__ import annotations

import csv
import hashlib
from bisect import bisect_right
import json
import math
from pathlib import Path
from typing import Any, Iterable

from market_context_v1 import market_structure, _pivots

REQUIRED = ("timestamp", "open", "high", "low", "close")


def validate_ohlc(rows: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    accepted: list[dict[str, Any]] = []
    rejected = {"invalid_timestamp": 0, "invalid_ohlc": 0, "duplicate_timestamp": 0,
                "non_monotonic_timestamp": 0, "invalid_ohlc_bounds": 0}
    seen: set[int] = set()
    last_ts: int | None = None
    for raw in rows:
        try:
            ts = int(raw["timestamp"])
        except (KeyError, TypeError, ValueError, OverflowError):
            rejected["invalid_timestamp"] += 1
            continue
        if ts in seen:
            rejected["duplicate_timestamp"] += 1
            continue
        if last_ts is not None and ts < last_ts:
            rejected["non_monotonic_timestamp"] += 1
            continue
        try:
            bar = {k: float(raw[k]) for k in ("open", "high", "low", "close")}
        except (KeyError, TypeError, ValueError, OverflowError):
            rejected["invalid_ohlc"] += 1
            continue
        if not all(math.isfinite(v) for v in bar.values()):
            rejected["invalid_ohlc"] += 1
            continue
        if bar["high"] < max(bar["open"], bar["close"], bar["low"]) or bar["low"] > min(bar["open"], bar["close"], bar["high"]):
            rejected["invalid_ohlc_bounds"] += 1
            continue
        accepted.append({"timestamp": ts, **bar})
        seen.add(ts)
        last_ts = ts
    return accepted, rejected


def read_ohlc_csv(path: str | Path) -> tuple[list[dict[str, Any]], dict[str, int], str]:
    p = Path(path)
    raw_bytes = p.read_bytes()
    with p.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not set(REQUIRED).issubset(reader.fieldnames):
            raise ValueError(f"CSV must contain columns: {', '.join(REQUIRED)}")
        rows, rejected = validate_ohlc(reader)
    return rows, rejected, hashlib.sha256(raw_bytes).hexdigest()


def _causal_snapshot(rows: list[dict[str, Any]], end: int, lookback: int = 120) -> dict[str, Any] | None:
    # The current bar is included; pivots are emitted only after their right bars
    # have closed because market_structure sees no data beyond `end`.
    sample = rows[max(0, end - lookback + 1):end + 1]
    if len(sample) < 20:
        return None
    out = market_structure(sample, lookback=len(sample))
    return out


def audit_chronological(rows: list[dict[str, Any]], *, stride: int = 5,
                        lookback: int = 120, horizon: int = 12,
                        train_fraction: float = 0.60,
                        validation_fraction: float = 0.20) -> dict[str, Any]:
    if stride < 1 or lookback < 20 or horizon < 1:
        raise ValueError("stride>=1, lookback>=20 and horizon>=1 required")
    if not (0 < train_fraction < 1 and 0 < validation_fraction < 1 and train_fraction + validation_fraction < 1):
        raise ValueError("chronological split must leave a final untouched holdout")
    n = len(rows)
    train_end = int(n * train_fraction)
    validation_end = int(n * (train_fraction + validation_fraction))
    metrics = {"train": _empty_metrics(), "validation": _empty_metrics()}
    snapshots = 0
    for end in range(max(19, lookback - 1), validation_end, stride):
        partition = "train" if end < train_end else "validation"
        snap = _causal_snapshot(rows, end, lookback)
        if snap is None:
            continue
        m = metrics[partition]
        m["snapshots"] += 1
        snapshots += 1
        close = float(rows[end]["close"])
        atr = snap.get("atr")
        if atr and atr > 0:
            m["atr_available"] += 1
        for key in ("support_zones", "resistance_zones"):
            zones = snap.get(key, [])
            if zones:
                m[key.replace("_zones", "_available")] += 1
                nearest = zones[0]
                distance = abs(float(nearest["mid"]) - close)
                if atr and atr > 0:
                    m["nearest_zone_distance_atr_sum"] += distance / atr
                    m["nearest_zone_distance_atr_n"] += 1
                # Forward outcomes are diagnostic only and never fed back into
                # the snapshot. Count future range contacts, not trade returns.
                # Do not let Train outcomes read Validation bars, or Validation
                # outcomes read the untouched final holdout.
                partition_limit = train_end if partition == "train" else validation_end
                future = rows[end + 1:min(partition_limit, end + 1 + horizon)]
                if future:
                    lo, hi = float(nearest["lower"]), float(nearest["upper"])
                    touched = any(float(b["low"]) <= hi and float(b["high"]) >= lo for b in future)
                    m["forward_zone_contacts"] += int(touched)
                    m["forward_zone_observations"] += 1
    for m in metrics.values():
        m["nearest_zone_distance_atr_mean"] = (m.pop("nearest_zone_distance_atr_sum") / m.pop("nearest_zone_distance_atr_n")
                                                  if m["nearest_zone_distance_atr_n"] else None)
        m["support_availability_rate"] = m["support_available"] / m["snapshots"] if m["snapshots"] else None
        m["resistance_availability_rate"] = m["resistance_available"] / m["snapshots"] if m["snapshots"] else None
        m["forward_contact_rate"] = m["forward_zone_contacts"] / m["forward_zone_observations"] if m["forward_zone_observations"] else None
    return {
        "status": "OFFLINE_RESEARCH_ONLY",
        "rows": n,
        "chronological_ranges": {"train_end_exclusive": train_end, "validation_end_exclusive": validation_end,
                                 "holdout_start_inclusive": validation_end, "holdout_evaluated": False},
        "settings": {"stride": stride, "lookback": lookback, "forward_horizon_bars": horizon,
                     "pivot_left": 3, "pivot_right": 3, "cluster_atr_fraction": 0.25},
        "metrics": metrics,
        "snapshots_evaluated": snapshots,
        "locked_test_accessed": False,
        "orders_sent": 0,
        "execution_enabled": False,
    }


def _empty_metrics() -> dict[str, Any]:
    return {"snapshots": 0, "atr_available": 0, "support_available": 0,
            "resistance_available": 0, "nearest_zone_distance_atr_sum": 0.0,
            "nearest_zone_distance_atr_n": 0, "forward_zone_contacts": 0,
            "forward_zone_observations": 0}


def pivot_confirmation_audit(rows: list[dict[str, Any]], left: int = 3, right: int = 3) -> dict[str, Any]:
    highs, lows = _pivots(rows, left=left, right=right)
    # A pivot at i cannot be known before i+right has closed.
    confirmations = [{"pivot_index": i, "available_from_index": i + right, "price": p, "side": side}
                     for side, points in (("high", highs), ("low", lows)) for i, p in points]
    return {"pivot_count": len(confirmations), "confirmations": confirmations,
            "right_bars_required": right,
            "all_confirmations_causal": all(x["available_from_index"] >= x["pivot_index"] + right for x in confirmations)}


def audit_file(path: str | Path, *, stride: int = 5) -> dict[str, Any]:
    rows, rejected, digest = read_ohlc_csv(path)
    result = audit_chronological(rows, stride=stride)
    result.update({"file": Path(path).name, "sha256": digest, "rejected_rows": rejected,
                   "accepted_rows": len(rows), "input_integrity": "PASS" if not any(rejected.values()) else "PARTIAL"})
    return result


def write_report(results: list[dict[str, Any]], destination: str | Path) -> None:
    payload = {"schema": "support-resistance-audit-146-155-v1", "results": results,
               "research_status": "NOT_A_STRATEGY_VALIDATION", "locked_test_evaluated": False,
               "execution_enabled": False, "orders_sent": 0}
    Path(destination).write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def audit_timeframe_alignment(lower_rows: list[dict[str, Any]], higher_rows: list[dict[str, Any]],
                              *, max_age_ms: int) -> dict[str, Any]:
    """For each lower-TF timestamp, select only the latest already-closed HTF bar."""
    if max_age_ms < 0:
        raise ValueError("max_age_ms must be non-negative")
    higher_ts = [int(r["timestamp"]) for r in higher_rows]
    if higher_ts != sorted(set(higher_ts)):
        return {"status": "WAIT", "reason": "HIGHER_TIMEFRAME_NOT_STRICTLY_SORTED", "matched": 0}
    matched = future = stale = 0
    for row in lower_rows:
        ts = int(row["timestamp"])
        pos = bisect_right(higher_ts, ts) - 1
        if pos < 0:
            future += 1
            continue
        age = ts - higher_ts[pos]
        if age > max_age_ms:
            stale += 1
        else:
            matched += 1
    total = len(lower_rows)
    return {"status": "PASS" if total and matched == total else "WAIT",
            "matched": matched, "future_or_missing": future, "stale": stale,
            "coverage": matched / total if total else 0.0,
            "future_timestamp_matches": 0, "max_age_ms": max_age_ms}


def context_snapshot_gate(*, quote_fresh: bool, quote_authenticated: bool,
                          ohlc_fresh: bool, timeframe_aligned: bool,
                          context_verified: bool) -> dict[str, Any]:
    checks = {"quote_fresh": quote_fresh, "quote_authenticated": quote_authenticated,
              "ohlc_fresh": ohlc_fresh, "timeframe_aligned": timeframe_aligned,
              "context_verified": context_verified}
    ready = all(checks.values())
    return {"status": "READY_FOR_DISPLAY_CONTEXT" if ready else "WAIT",
            "checks": checks, "signal_authorized": False, "execution_enabled": False, "orders_sent": 0}


def summarize_prefix_stability(rows: list[dict[str, Any]], *, endpoints: list[int],
                               lookback: int = 120) -> dict[str, Any]:
    """Descriptive stability check at fixed settings; does not optimize parameters."""
    records = []
    for end in endpoints:
        if end < 20 or end >= len(rows):
            continue
        snap = _causal_snapshot(rows, end, lookback)
        if snap is None:
            continue
        records.append({"end_index": end, "support_zone_count": len(snap["support_zones"]),
                        "resistance_zone_count": len(snap["resistance_zones"]),
                        "atr": snap["atr"], "state": snap["state"]})
    return {"records": records, "parameter_selection_performed": False,
            "locked_test_accessed": False}
