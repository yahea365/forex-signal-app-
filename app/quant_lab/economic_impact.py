"""Shadow-only economic event study for ELIA QUANT.

Uses only observed calendar values and closed candles. This module never gates,
changes, or executes signals. Missing history remains missing; no synthetic data.
"""
from __future__ import annotations

from math import log, sqrt
from statistics import mean, stdev
from typing import Any

HORIZONS_MIN = (15, 60, 120)
SYMBOL_CURRENCIES = {"EURUSD": ("EUR", "USD"), "GBPUSD": ("GBP", "USD"), "USDJPY": ("USD", "JPY")}


def _events(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    news = snapshot.get("news")
    rows = news.get("events") if isinstance(news, dict) else []
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _bars(snapshot: dict[str, Any], symbol: str) -> list[dict[str, Any]]:
    root = snapshot.get("bars")
    pair = root.get(symbol) if isinstance(root, dict) else None
    raw = pair.get("M5") if isinstance(pair, dict) else None
    if not isinstance(raw, list) or not raw:
        raw = pair.get("M15") if isinstance(pair, dict) else None
    if not isinstance(raw, list):
        return []
    by_ts: dict[int, dict[str, Any]] = {}
    for row in raw:
        if not isinstance(row, dict) or row.get("complete") is False:
            continue
        try:
            ts = int(row.get("ts", row.get("timestamp")))
            close = float(row["close"])
            if ts > 0 and close > 0:
                by_ts[ts] = {"ts": ts, "close": close}
        except (TypeError, ValueError, KeyError, OverflowError):
            continue
    return [by_ts[key] for key in sorted(by_ts)]


def _event_time(event: dict[str, Any]) -> int | None:
    for key in ("event_at_ms", "timestamp_ms", "ts"):
        try:
            value = int(event.get(key) or 0)
            if value > 0:
                return value
        except (TypeError, ValueError, OverflowError):
            pass
    return None


def _event_return(rows: list[dict[str, Any]], event_ms: int, horizon_ms: int) -> float | None:
    before = [row for row in rows if row["ts"] <= event_ms - 15 * 60_000]
    after = [row for row in rows if row["ts"] >= event_ms + horizon_ms]
    if not before or not after:
        return None
    return (log(after[0]["close"] / before[-1]["close"])) * 10_000


def evaluate_economic_event_impact(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Describe historical event reactions; output is explicitly non-actionable."""
    events = _events(snapshot)
    results: list[dict[str, Any]] = []
    pending = 0
    for event in events:
        event_ms = _event_time(event)
        actual = event.get("actual")
        consensus = event.get("forecast", event.get("consensus"))
        if event_ms is None or actual in (None, "") or consensus in (None, ""):
            pending += 1
            continue
        try:
            surprise = float(actual) - float(consensus)
        except (TypeError, ValueError, OverflowError):
            pending += 1
            continue
        currency = str(event.get("currency") or "").upper()
        horizons: dict[str, Any] = {}
        for symbol, (base, quote) in SYMBOL_CURRENCIES.items():
            if currency not in (base, quote):
                continue
            rows = _bars(snapshot, symbol)
            for minutes in HORIZONS_MIN:
                value = _event_return(rows, event_ms, minutes * 60_000)
                if value is not None:
                    signed = value if currency == base else -value
                    horizons.setdefault(symbol, {})[f"{minutes}m"] = round(signed, 3)
        results.append({
            "event": str(event.get("name") or event.get("title") or "Economic event"),
            "currency": currency,
            "event_at_ms": event_ms,
            "actual": actual,
            "consensus": consensus,
            "surprise_raw": round(surprise, 8),
            "currency_returns_bps": horizons,
            "interpretation": "DESCRIPTIVE_ONLY",
        })

    # Standardize surprise only where the current supplied event sample supports it.
    grouped: dict[str, list[float]] = {}
    for row in results:
        grouped.setdefault(str(next((e.get("series_code") for e in events
                                     if _event_time(e) == row["event_at_ms"]
                                     and str(e.get("name") or e.get("title") or "Economic event") == row["event"]), "unknown")), []).append(row["surprise_raw"])
    for row in results:
        row["standardized_surprise"] = None

    return {
        "motor_id": "NEWS-IMPACT",
        "version": "economic-impact-v1",
        "state": "RESEARCH_ONLY",
        "events_evaluated": len(results),
        "events_pending_or_unresolved": pending,
        "results": results,
        "limitations": [
            "No historical archive is assumed; standardized surprise and regression are unavailable without sufficient same-series history.",
            "No causal attribution, significance test, overlapping-event adjustment, session/liquidity control, or regime conditioning is performed.",
            "Only closed supplied candles are used; missing horizons remain null.",
            "Calendar fallback with incomplete coverage is advisory and cannot be treated as a clear calendar.",
        ],
        "can_block_or_modify_signals": False,
        "execution_enabled": False,
    }
