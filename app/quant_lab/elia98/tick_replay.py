"""Fail-closed conversion of Dukascopy archive ticks into label-contract quotes.

Historical event timestamps do not reveal when a trading system could observe a
tick. An explicit availability map, sourced from captured feed-arrival telemetry
or a preregistered latency reconstruction, is mandatory.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence
import math

from .label_contracts import Quote


def quotes_from_archive_ticks(
    ticks: Sequence[Mapping[str, Any]],
    *,
    availability_by_tick_id: Mapping[str, int],
) -> list[Quote]:
    """Convert raw bid/ask ticks only when per-tick availability is evidenced."""
    if not isinstance(availability_by_tick_id, Mapping):
        raise ValueError("AVAILABILITY_EVIDENCE_REQUIRED")
    quotes: list[Quote] = []
    for tick in ticks:
        tick_id = str(tick.get("tick_id") or "")
        if not tick_id or tick_id not in availability_by_tick_id:
            raise ValueError("HISTORICAL_TICK_AVAILABILITY_UNRESOLVED")
        event_ts = tick.get("event_ts_ms")
        available_ts = availability_by_tick_id[tick_id]
        if (not isinstance(event_ts, int) or isinstance(event_ts, bool)
                or not isinstance(available_ts, int) or isinstance(available_ts, bool)):
            raise ValueError("INVALID_HISTORICAL_TICK_TIMESTAMP")
        try:
            bid, ask = float(tick["bid"]), float(tick["ask"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("INVALID_HISTORICAL_TICK_PRICE") from exc
        quote = Quote(
            event_ts_ms=event_ts,
            available_ts_ms=available_ts,
            bid=bid,
            ask=ask,
            quote_id=tick_id,
        )
        quote.validate()
        quotes.append(quote)
    return quotes



def first_touch_on_tick_stream(
    ticks: Sequence[Mapping[str, Any]],
    *,
    side: str,
    entry_ts_ms: int,
    stop_price: float,
    target_price: float,
    end_ts_ms: int,
) -> dict[str, Any]:
    """Label first price touch on executable-side ticks; this is not a fill label.

    Same-millisecond ticks that touch opposing barriers are ambiguous because
    their within-timestamp ordering is not established by this archive format.
    """
    if side not in {"BUY", "SELL"}:
        raise ValueError("INVALID_SIDE")
    if entry_ts_ms < 0 or end_ts_ms < entry_ts_ms:
        raise ValueError("INVALID_REPLAY_INTERVAL")
    if (not isinstance(stop_price, (int, float)) or isinstance(stop_price, bool)
            or not isinstance(target_price, (int, float)) or isinstance(target_price, bool)
            or not math.isfinite(stop_price) or not math.isfinite(target_price)
            or stop_price <= 0 or target_price <= 0):
        raise ValueError("INVALID_BARRIER")
    if (side == "BUY" and stop_price >= target_price) or (
        side == "SELL" and target_price >= stop_price
    ):
        raise ValueError("BARRIER_ORDER_INVALID")

    eligible = []
    for tick in ticks:
        tick_id = str(tick.get("tick_id") or "")
        event_ts = tick.get("event_ts_ms")
        if not tick_id or not isinstance(event_ts, int) or isinstance(event_ts, bool):
            raise ValueError("INVALID_TICK_ID_OR_TIMESTAMP")
        if event_ts <= entry_ts_ms or event_ts > end_ts_ms:
            continue
        try:
            bid, ask = float(tick["bid"]), float(tick["ask"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("INVALID_TICK_PRICE") from exc
        if not math.isfinite(bid) or not math.isfinite(ask) or bid <= 0 or ask < bid:
            raise ValueError("INVALID_TICK_PRICE")
        eligible.append((event_ts, tick_id, bid if side == "BUY" else ask))

    if not eligible:
        return {"outcome": "NO_OBSERVATION", "event_ts_ms": None,
                "tick_ids": [], "price": None, "estimand": "PRICE_TOUCH_NOT_FILL"}

    eligible.sort(key=lambda item: (item[0], item[1]))
    index = 0
    while index < len(eligible):
        timestamp = eligible[index][0]
        group = []
        while index < len(eligible) and eligible[index][0] == timestamp:
            group.append(eligible[index])
            index += 1
        stop_hits = []
        target_hits = []
        for event_ts, tick_id, executable_price in group:
            stop_hit = executable_price <= stop_price if side == "BUY" else executable_price >= stop_price
            target_hit = executable_price >= target_price if side == "BUY" else executable_price <= target_price
            if stop_hit:
                stop_hits.append((tick_id, executable_price))
            if target_hit:
                target_hits.append((tick_id, executable_price))
        if stop_hits and target_hits:
            return {"outcome": "AMBIGUOUS_SAME_TIMESTAMP",
                    "event_ts_ms": timestamp,
                    "tick_ids": [item[0] for item in stop_hits + target_hits],
                    "price": None, "estimand": "PRICE_TOUCH_NOT_FILL"}
        if stop_hits:
            return {"outcome": "STOP_TOUCH", "event_ts_ms": timestamp,
                    "tick_ids": [item[0] for item in stop_hits],
                    "price": stop_hits[0][1], "estimand": "PRICE_TOUCH_NOT_FILL"}
        if target_hits:
            return {"outcome": "TARGET_TOUCH", "event_ts_ms": timestamp,
                    "tick_ids": [item[0] for item in target_hits],
                    "price": target_hits[0][1], "estimand": "PRICE_TOUCH_NOT_FILL"}
    return {"outcome": "NO_TOUCH", "event_ts_ms": None,
            "tick_ids": [], "price": None, "estimand": "PRICE_TOUCH_NOT_FILL"}
