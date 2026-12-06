"""Steps 134-145: offline quote evidence compatibility, audit, comparison and readiness.
No live-provider authentication, signal generation, or order execution is performed.
"""
from __future__ import annotations
import csv, hashlib, json, math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

from paper_governance_steps122_132 import QuoteRecord, canonical, digest
from quote_csv_importer_step133 import import_quote_csv

ALLOWED_SYMBOLS = {"EUR/USD", "GBP/USD"}


def import_and_normalize(path: str | Path) -> dict[str, Any]:
    """Step 134: accept the legacy six-column contract plus optional provider_symbol."""
    p = Path(path)
    raw = p.read_bytes()
    text = raw.decode("utf-8-sig", errors="strict")
    try:
        reader = csv.reader(text.splitlines())
        headers = next(reader)
    except StopIteration as exc:
        raise ValueError("header_missing") from exc
    normalized = [str(h).strip().lower() for h in headers]
    required = {"symbol", "source_timestamp", "received_timestamp", "bid", "ask", "provider"}
    if len(normalized) != len(set(normalized)):
        raise ValueError("duplicate_headers")
    if set(normalized) not in (required, required | {"provider_symbol"}):
        raise ValueError("required_columns_mismatch")
    # The canonical importer owns all row-level validation and quarantine behavior.
    result = import_quote_csv(p)
    kept = []
    for row in result["accepted"]:
        ps = row.get("provider_symbol")
        if ps is not None and (len(ps) > 80 or any(ord(c) < 32 for c in ps)):
            result["quarantine"].append({"line": None, "reason": "provider_symbol_metadata_invalid"})
            result["rows_quarantined"] += 1
        else:
            kept.append(row)
    result["accepted"] = kept
    result["rows_accepted"] = len(kept)
    result["symbol_counts"] = {s: sum(1 for x in kept if x["symbol"] == s) for s in ("EUR/USD", "GBP/USD")}
    result["contract_version"] = 2 if "provider_symbol" in normalized else 1
    result["provider_symbol_column_present"] = "provider_symbol" in normalized
    return result


def to_quote_records(import_result: dict[str, Any]) -> list[QuoteRecord]:
    """Step 135: map offline rows to legacy-compatible QuoteRecord instances."""
    if import_result.get("is_live") is not False or import_result.get("signal_eligible") is not False:
        raise ValueError("offline_import_required")
    out = []
    for i, row in enumerate(import_result.get("accepted", []), 1):
        q = QuoteRecord(
            quote_id=f"offline:{import_result['sha256'][:16]}:{i}",
            symbol=row["symbol"], provider=row["provider"],
            source_timestamp_ms=row["source_timestamp_ms"],
            received_timestamp_ms=row["received_timestamp_ms"], sequence=i,
            bid=row["bid"], ask=row["ask"])
        q.validate(); out.append(q)
    return out


def build_import_audit(import_result: dict[str, Any]) -> dict[str, Any]:
    """Step 136: human-reviewable audit summary; does not authenticate source."""
    accepted = import_result.get("accepted", [])
    quarantine = import_result.get("quarantine", [])
    return {
        "audit_schema_version": 1,
        "source_file": import_result.get("source_file"),
        "source_sha256": import_result.get("sha256"),
        "contract_version": import_result.get("contract_version", 1),
        "provider_symbol_column_present": bool(import_result.get("provider_symbol_column_present", False)),
        "rows_seen": len(accepted) + len(quarantine),
        "rows_accepted": len(accepted), "rows_quarantined": len(quarantine),
        "quarantine_reasons": dict(sorted((r["reason"], sum(x["reason"] == r["reason"] for x in quarantine)) for r in quarantine)),
        "symbol_counts": import_result.get("symbol_counts", {}),
        "evidence_type": "OFFLINE_IMPORTED_HISTORICAL",
        "source_authenticated": False, "is_live": False,
        "signal_eligible": False, "execution_enabled": False,
        "audit_sha256": digest({"source_sha256": import_result.get("sha256"), "accepted": len(accepted), "quarantine": quarantine}),
    }


def compare_quote_sets(left: Iterable[QuoteRecord], right: Iterable[QuoteRecord], *, tolerance_pips: float = 0.5) -> dict[str, Any]:
    """Step 137: timestamp-aligned comparison of two supplied datasets only."""
    if not math.isfinite(tolerance_pips) or tolerance_pips < 0:
        raise ValueError("invalid_tolerance")
    def index(rows):
        out = {}
        for q in rows:
            q.validate(); key = (q.symbol, q.source_timestamp_ms)
            if key in out: raise ValueError("duplicate_symbol_timestamp")
            out[key] = q
        return out
    a, b = index(left), index(right)
    keys = sorted(set(a) & set(b))
    diffs = []
    for key in keys:
        qa, qb = a[key], b[key]
        pip = 0.01 if qa.symbol == "EUR/USD" and False else 0.0001
        mid_a, mid_b = (qa.bid + qa.ask) / 2, (qb.bid + qb.ask) / 2
        diffs.append(abs(mid_a - mid_b) / pip)
    return {
        "status": "COMPARISON_ONLY_NOT_AUTHENTICATION",
        "left_count": len(a), "right_count": len(b), "matched_count": len(keys),
        "left_only_count": len(set(a) - set(b)), "right_only_count": len(set(b) - set(a)),
        "mean_abs_mid_difference_pips": sum(diffs) / len(diffs) if diffs else None,
        "max_abs_mid_difference_pips": max(diffs) if diffs else None,
        "within_tolerance_count": sum(x <= tolerance_pips for x in diffs),
        "tolerance_pips": tolerance_pips,
        "source_authenticated": False, "signal_eligible": False, "execution_enabled": False,
    }


def quote_health(quotes: Iterable[QuoteRecord], *, now_ms: int, max_age_ms: int = 30_000) -> dict[str, Any]:
    """Step 138: coverage and staleness summary; no provider trust inference."""
    if isinstance(now_ms, bool) or not isinstance(now_ms, int) or now_ms <= 0: raise ValueError("invalid_now_ms")
    if isinstance(max_age_ms, bool) or not isinstance(max_age_ms, int) or max_age_ms <= 0: raise ValueError("invalid_max_age_ms")
    qs = list(quotes)
    for q in qs: q.validate()
    fresh = [q for q in qs if 0 <= now_ms - q.received_timestamp_ms <= max_age_ms]
    future = [q for q in qs if q.received_timestamp_ms > now_ms]
    by_symbol = {s: sum(q.symbol == s for q in fresh) for s in sorted(ALLOWED_SYMBOLS)}
    return {"status": "DATA_PRESENT_NOT_AUTHENTICATED" if fresh else "WAIT", "total": len(qs),
            "fresh": len(fresh), "stale": len(qs)-len(fresh)-len(future), "future_timestamp": len(future),
            "fresh_by_symbol": by_symbol, "source_authenticated": False,
            "signal_eligible": False, "execution_enabled": False}


def context_source_gate(*, dxy_status: str, news_status: str, max_age_ok: bool, source_authenticated: bool) -> dict[str, Any]:
    """Steps 139-140: fail-closed gate for external context; status must be explicitly VERIFIED."""
    blockers = []
    if dxy_status != "VERIFIED": blockers.append("DXY_NOT_VERIFIED")
    if news_status != "VERIFIED": blockers.append("NEWS_NOT_VERIFIED")
    if not max_age_ok: blockers.append("CONTEXT_STALE_OR_TIME_INVALID")
    if not source_authenticated: blockers.append("CONTEXT_SOURCE_NOT_AUTHENTICATED")
    return {"status": "CONTEXT_AVAILABLE_FOR_REVIEW" if not blockers else "WAIT",
            "blockers": blockers, "signal_eligible": False, "execution_enabled": False}


def forward_paper_gate(*, quote_health_report: dict[str, Any], context_gate: dict[str, Any], broker_costs_verified: bool, strategy_approved: bool) -> dict[str, Any]:
    """Steps 141-142: explicit gate; does not start a live process or create trades."""
    blockers = []
    if quote_health_report.get("fresh", 0) <= 0: blockers.append("NO_FRESH_QUOTES")
    if quote_health_report.get("source_authenticated") is not True: blockers.append("QUOTE_SOURCE_NOT_AUTHENTICATED")
    if context_gate.get("status") != "CONTEXT_AVAILABLE_FOR_REVIEW": blockers.append("MARKET_CONTEXT_NOT_VERIFIED")
    if not broker_costs_verified: blockers.append("BROKER_COSTS_NOT_VERIFIED")
    if not strategy_approved: blockers.append("STRATEGY_NOT_APPROVED")
    return {"status": "ELIGIBLE_FOR_SUPERVISED_PAPER_REVIEW" if not blockers else "RESEARCH_HOLD",
            "blockers": blockers, "orders_sent": 0, "execution_enabled": False}


def export_mobile_audit(audit: dict[str, Any], path: str | Path) -> str:
    """Steps 143-144: compact read-only mobile audit export."""
    payload = {**audit, "mobile_view_schema": 1, "read_only": True,
               "is_live": False, "signal_eligible": False, "execution_enabled": False}
    Path(path).write_bytes(canonical(payload) + b"\n")
    return hashlib.sha256(canonical(payload)).hexdigest()


def pipeline_status() -> dict[str, Any]:
    """Step 145: consolidated truthful implementation status."""
    return {"csv_import": "IMPLEMENTED_OFFLINE", "quote_record_compatibility": "IMPLEMENTED",
            "audit_export": "IMPLEMENTED_READ_ONLY", "two_source_comparison": "IMPLEMENTED_FILE_BASED_ONLY",
            "dxy_live": "NOT_VERIFIED", "news_live": "NOT_VERIFIED", "live_quotes": "NOT_VERIFIED",
            "forward_paper_live": "NOT_STARTED", "android_apk": "NOT_BUILT",
            "strategy_status": "RESEARCH_HOLD", "execution_enabled": False}
