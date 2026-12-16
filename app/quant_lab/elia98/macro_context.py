"""Advisory macro-context annotation for ELIA 98 engine outputs.

DXY/news never hard-veto a technical engine. They add explicit context,
currency exposure and event-risk warnings; missing context remains UNKNOWN.
"""
from __future__ import annotations

from typing import Any

PAIR_CURRENCIES = {
    "EURUSD": ("EUR", "USD"),
    "GBPUSD": ("GBP", "USD"),
}


def macro_context_for(symbol: str, side: str, snapshot: dict[str, Any],
                      now_ms: int | None = None) -> dict[str, Any]:
    import time
    now = int(time.time() * 1000) if now_ms is None else int(now_ms)
    dxy = snapshot.get("dxy") if isinstance(snapshot.get("dxy"), dict) else {}
    news = snapshot.get("news") if isinstance(snapshot.get("news"), dict) else {}
    dxy_trend = str(dxy.get("trend") or "UNKNOWN").upper()
    pair_expected = {"BUY": "SELL", "SELL": "BUY"}.get(dxy_trend, "NEUTRAL")
    if pair_expected in {"BUY", "SELL"} and side in {"BUY", "SELL"}:
        dxy_alignment = "ALIGNED" if side == pair_expected else "CONFLICTING"
    elif dxy_trend == "NEUTRAL":
        dxy_alignment = "NEUTRAL"
    else:
        dxy_alignment = "UNKNOWN"

    currencies = PAIR_CURRENCIES.get(symbol, ())
    relevant = []
    imminent = []
    for event in (news.get("events") or []) if isinstance(news, dict) else []:
        if not isinstance(event, dict) or str(event.get("currency") or "").upper() not in currencies:
            continue
        item = {
            "id": event.get("id"),
            "name": event.get("name"),
            "currency": str(event.get("currency")).upper(),
            "impact": str(event.get("impact") or "unknown").lower(),
            "event_at_ms": event.get("event_at_ms"),
            "time_mode": event.get("time_mode", "unknown"),
            "advisory_only": True,
        }
        relevant.append(item)
        stamp = event.get("event_at_ms")
        if isinstance(stamp, (int, float)) and 0 <= int(stamp) - now <= 15 * 60_000:
            imminent.append(item)

    high = [item for item in imminent if item["impact"] == "high"]
    medium = [item for item in imminent if item["impact"] == "medium"]
    warnings = []
    if dxy_alignment == "CONFLICTING":
        warnings.append("DXY_DIRECTION_CONFLICT_ADVISORY_ONLY")
    if high:
        warnings.append("HIGH_IMPACT_EVENT_WITHIN_15_MINUTES_ADVISORY_ONLY")
    elif medium:
        warnings.append("MEDIUM_IMPACT_EVENT_WITHIN_15_MINUTES_ADVISORY_ONLY")
    if not dxy:
        warnings.append("DXY_CONTEXT_UNKNOWN")
    if not news or news.get("status") == "unknown":
        warnings.append("NEWS_CONTEXT_UNKNOWN")

    return {
        "dxy": {
            "status": dxy.get("status", "unknown"),
            "value": dxy.get("value"),
            "trend": dxy_trend,
            "pair_alignment": dxy_alignment,
            "source": dxy.get("source"),
            "advisory_only": True,
        },
        "news": {
            "status": news.get("status", "unknown"),
            "coverage_complete": bool(news.get("coverage_complete", False)),
            "relevant_event_count": len(relevant),
            "imminent_event_count": len(imminent),
            "high_impact_within_15m": len(high),
            "medium_impact_within_15m": len(medium),
            "events": relevant[:30],
            "advisory_only": True,
        },
        "warnings": warnings,
        "decision_effect": "ANNOTATION_ONLY_NO_HARD_VETO",
        "execution_enabled": False,
    }


def annotate_engine_outputs(outputs: list[dict[str, Any]],
                            snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    import copy
    annotated = []
    for output in outputs:
        item = copy.deepcopy(output)
        item["macro_context"] = macro_context_for(
            str(item.get("symbol") or ""),
            str(item.get("side") or "WAIT"),
            snapshot,
        )
        item.setdefault("warnings", [])
        item["warnings"] = list(dict.fromkeys(
            list(item["warnings"]) + item["macro_context"]["warnings"]
        ))
        annotated.append(item)
    return annotated
