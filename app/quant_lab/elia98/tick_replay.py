"""Fail-closed conversion of Dukascopy archive ticks into label-contract quotes.

Historical event timestamps do not reveal when a trading system could observe a
tick. An explicit availability map, sourced from captured feed-arrival telemetry
or a preregistered latency reconstruction, is mandatory.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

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
