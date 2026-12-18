"""Daily outcome audit and evidence-led improvement proposals.

Outcomes derived from closed OHLC candles are proxies, never broker fills.
This module reports uncertainty explicitly and cannot alter execution routing.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

FAMILIES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")


def _created_ms(item: dict[str, Any]) -> int | None:
    raw = item.get("signal_created_ms") or item.get("created_ms")
    try:
        value = int(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if value <= 0:
        return None
    return value * 1000 if value < 10**12 else value


def _family(item: dict[str, Any]) -> str:
    horizon = str(item.get("horizon") or item.get("cycle") or "").upper()
    if horizon == "REVERSAL":
        return "FUTURE_TURNING_POINT"
    if horizon in FAMILIES:
        return horizon
    card_type = str(item.get("card_type") or "").upper()
    if card_type in FAMILIES:
        return card_type
    return "UNKNOWN"


def _session_for_timestamp(created_ms: int) -> str:
    """Approximate FX sessions using IANA local clocks; DST is handled automatically."""
    instant = datetime.fromtimestamp(created_ms / 1000, tz=timezone.utc)
    tokyo = instant.astimezone(ZoneInfo("Asia/Tokyo")).hour
    london = instant.astimezone(ZoneInfo("Europe/London")).hour
    new_york = instant.astimezone(ZoneInfo("America/New_York")).hour
    asia_on = 9 <= tokyo < 18
    london_on = 8 <= london < 17
    ny_on = 8 <= new_york < 17
    if london_on and ny_on:
        return "LONDON_NEW_YORK_OVERLAP"
    if asia_on and london_on:
        return "ASIA_LONDON_OVERLAP"
    if london_on:
        return "LONDON"
    if ny_on:
        return "NEW_YORK"
    if asia_on:
        return "ASIA"
    return "OFF_PEAK_OR_ROLLOVER"


def _outcome(status: str, highest_target: int) -> str:
    value = status.upper()
    if value.startswith("TP") and "REACHED" in value:
        return "TARGET_REACHED"
    if value.startswith("STOP_AFTER_TP"):
        return "PARTIAL_THEN_STOP"
    if value in {"STOP_LOSS", "SL", "STOPPED"}:
        return "STOP_LOSS"
    if value in {"AMBIGUOUS_SAME_CANDLE", "AMBIGUOUS"}:
        return "AMBIGUOUS"
    if value in {"EXPIRED", "EXPIRED_WITHOUT_TP_SL"}:
        return "EXPIRED"
    if value.startswith("UNVERIFIED") or value in {
        "INSUFFICIENT_VALIDATED_CANDLES", "LEFT_CENSORED_INSUFFICIENT_HISTORY",
        "STALE_CANDLES_NO_REVIEW", "WAITING_FOR_SOURCE_TIMESTAMP",
        "WAITING_FOR_CLOSED_BAR", "OPEN",
    }:
        return "UNVERIFIED_OR_PENDING"
    if highest_target > 0:
        return "TARGET_REACHED"
    return "OTHER_OR_UNKNOWN"


def build_daily_audit(
    reviews: list[dict[str, Any]],
    *,
    day: str | None = None,
    timezone_name: str = "Europe/Berlin",
) -> dict[str, Any]:
    """Summarize signals created on a local calendar day, grouped by family."""
    zone = ZoneInfo(timezone_name)
    if day is None:
        day = datetime.now(zone).date().isoformat()
    try:
        start = datetime.fromisoformat(day).replace(tzinfo=zone)
    except ValueError as exc:
        raise ValueError("day must be YYYY-MM-DD") from exc
    end = start.replace(hour=0, minute=0, second=0, microsecond=0)
    from datetime import timedelta
    end = end + timedelta(days=1)
    start_ms = int(start.timestamp() * 1000)
    end_ms = int(end.timestamp() * 1000)

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    excluded = 0
    seen: set[str] = set()
    for item in reviews or []:
        if not isinstance(item, dict):
            continue
        created = _created_ms(item)
        if created is None or not start_ms <= created < end_ms:
            excluded += 1
            continue
        signal_id = str(item.get("signal_id") or "")
        if signal_id and signal_id in seen:
            continue
        if signal_id:
            seen.add(signal_id)
        family = _family(item)
        if family not in FAMILIES:
            excluded += 1
            continue
        status = str(item.get("status") or (item.get("review") or {}).get("status") or "UNKNOWN")
        highest = item.get("highest_target_reached", 0)
        try:
            highest = int(highest or 0)
        except (TypeError, ValueError):
            highest = 0
        outcome = _outcome(status, highest)
        grouped[family].append({
            "signal_id": signal_id or None,
            "symbol": str(item.get("symbol") or "UNKNOWN"),
            "status": status,
            "outcome": outcome,
            "highest_target_reached": highest,
            "execution_result_confirmed": item.get("execution_result_confirmed") is True,
            "method": item.get("method") or "UNKNOWN",
            "session": _session_for_timestamp(created),
        })

    family_reports: dict[str, Any] = {}
    all_rows = []
    for family in FAMILIES:
        rows = grouped.get(family, [])
        counts: dict[str, int] = defaultdict(int)
        for row in rows:
            counts[row["outcome"]] += 1
        resolved = counts["TARGET_REACHED"] + counts["STOP_LOSS"] + counts["PARTIAL_THEN_STOP"]
        confirmed = sum(1 for row in rows if row["execution_result_confirmed"])
        family_reports[family] = {
            "signals_created": len(rows),
            "outcomes": dict(sorted(counts.items())),
            "resolved_proxy_count": resolved,
            "target_reached_count": counts["TARGET_REACHED"],
            "stop_loss_count": counts["STOP_LOSS"],
            "partial_then_stop_count": counts["PARTIAL_THEN_STOP"],
            "ambiguous_count": counts["AMBIGUOUS"],
            "expired_count": counts["EXPIRED"],
            "unverified_or_pending_count": counts["UNVERIFIED_OR_PENDING"],
            "proxy_target_rate": round(counts["TARGET_REACHED"] / resolved, 4) if resolved else None,
            "broker_execution_confirmed_count": confirmed,
            "evidence_warning": (
                "OHLC_PROXY_NOT_BROKER_EXECUTION"
                if rows and confirmed == 0 else
                "MIXED_EXECUTION_EVIDENCE" if confirmed < len(rows) else "EXECUTION_EVIDENCE_PRESENT"
            ),
        }
        all_rows.extend(rows)

    session_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in all_rows:
        session_groups[row["session"]].append(row)
    session_reports = {}
    for session, rows in sorted(session_groups.items()):
        counts: dict[str, int] = defaultdict(int)
        for row in rows:
            counts[row["outcome"]] += 1
        resolved = counts["TARGET_REACHED"] + counts["STOP_LOSS"] + counts["PARTIAL_THEN_STOP"]
        session_reports[session] = {
            "signals_created": len(rows),
            "outcomes": dict(sorted(counts.items())),
            "resolved_proxy_count": resolved,
            "proxy_target_rate": round(counts["TARGET_REACHED"] / resolved, 4) if resolved else None,
            "execution_result_confirmed_count": sum(1 for row in rows if row["execution_result_confirmed"]),
        }

    family_session_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for family, rows in grouped.items():
        for row in rows:
            family_session_groups[(family, row["session"])].append(row)
    family_session_reports = {}
    for (family, session), rows in sorted(family_session_groups.items()):
        counts: dict[str, int] = defaultdict(int)
        for row in rows:
            counts[row["outcome"]] += 1
        resolved = counts["TARGET_REACHED"] + counts["STOP_LOSS"] + counts["PARTIAL_THEN_STOP"]
        family_session_reports[f"{family}|{session}"] = {
            "family": family,
            "session": session,
            "signals_created": len(rows),
            "outcomes": dict(sorted(counts.items())),
            "resolved_proxy_count": resolved,
            "proxy_target_rate": round(counts["TARGET_REACHED"] / resolved, 4) if resolved else None,
        }

    proposals = []
    for family, report in family_reports.items():
        total = report["signals_created"]
        if not total:
            continue
        if report["ambiguous_count"]:
            proposals.append({
                "family": family,
                "proposal": "IMPROVE_INTRABAR_ORDER_RESOLUTION",
                "reason": "Same-candle TP/SL touches are ambiguous.",
                "status": "RESEARCH_PROPOSAL_NOT_IMPLEMENTED",
            })
        if report["unverified_or_pending_count"] / total >= 0.25:
            proposals.append({
                "family": family,
                "proposal": "IMPROVE_OUTCOME_DATA_COVERAGE",
                "reason": "At least 25% of reviewed signals lack verifiable outcome data.",
                "status": "RESEARCH_PROPOSAL_NOT_IMPLEMENTED",
            })
        resolved = report["resolved_proxy_count"]
        if resolved >= 20 and report["proxy_target_rate"] is not None and report["proxy_target_rate"] < 0.45:
            proposals.append({
                "family": family,
                "proposal": "INVESTIGATE_ENTRY_AND_REGIME_FAILURES",
                "reason": "Proxy target rate is below 45% on at least 20 resolved observations.",
                "status": "RESEARCH_PROPOSAL_NOT_IMPLEMENTED",
            })

    return {
        "schema_version": "1.0",
        "audit_day": day,
        "timezone": timezone_name,
        "family_reports": family_reports,
        "session_reports": session_reports,
        "family_session_reports": family_session_reports,
        "session_classification": "APPROXIMATE_IANA_LOCAL_MARKET_HOURS_NOT_LIQUIDITY_MEASUREMENT",
        "signals_audited": len(all_rows),
        "excluded_missing_or_out_of_day_timestamp": excluded,
        "proposals": proposals,
        "methodology": "SIGNAL_CREATION_LOCAL_DAY; CLOSED_OHLC_OUTCOME_PROXY; NO_BROKER_FILL_CLAIM",
        "automatic_research_allowed": True,
        "automatic_live_strategy_change_allowed": False,
        "execution_enabled": False,
    }
