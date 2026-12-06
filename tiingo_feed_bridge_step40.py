"""Step 40: bridge Tiingo FX WebSocket callbacks into the normalized feed contract.

This is an adapter boundary, not a broker-authentication or signal-authorization
layer. Quote receipt never fabricates a HEARTBEAT; session state remains UNKNOWN
unless an independent trusted calendar supplies it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from live_feed_contract_step39 import (
    EventType, FeedEvent, FeedLifecycleMonitor, SessionState,
)


class TiingoFeedBridge:
    def __init__(self, *, monitor: FeedLifecycleMonitor | None = None,
                 clock_ms: Callable[[], int] | None = None) -> None:
        self.monitor = monitor or FeedLifecycleMonitor()
        self.clock_ms = clock_ms or (lambda: int(datetime.now(timezone.utc).timestamp() * 1000))
        self._event_counter = 0
        self._last_connected: bool | None = None
        self._last_events: list[dict[str, Any]] = []

    def _id(self, prefix: str) -> str:
        self._event_counter += 1
        return f"tiingo-{prefix}-{self._event_counter}"

    def on_quote(self, symbol: str, quote: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(quote, dict):
            raise ValueError("quote must be an object")
        source_ts = quote.get("ts")
        event = FeedEvent(
            schema_version="1.0", event_id=self._id("quote"), provider="tiingo_fx",
            symbol=symbol, event_type=EventType.QUOTE,
            source_timestamp_utc_ms=source_ts, received_at_utc_ms=self.clock_ms(),
            connected=True, bid=quote.get("bid"), ask=quote.get("ask"),
            sequence=quote.get("sequence"),
        )
        result = self.monitor.ingest(event)
        self._last_events.append(event.to_dict())
        return result

    def observe_connection(self, connected: bool, *, symbol: str) -> dict[str, Any] | None:
        if not isinstance(connected, bool):
            raise ValueError("connected must be boolean")
        if self._last_connected is connected:
            return None
        self._last_connected = connected
        now = self.clock_ms()
        event = FeedEvent(
            schema_version="1.0", event_id=self._id("connection"), provider="tiingo_fx",
            symbol=symbol, event_type=EventType.CONNECTION,
            source_timestamp_utc_ms=now, received_at_utc_ms=now,
            connected=connected,
        )
        result = self.monitor.ingest(event)
        self._last_events.append(event.to_dict())
        return result

    def evaluate(self, *, symbol: str, now_utc_ms: int | None = None,
                 session_state: SessionState = SessionState.UNKNOWN) -> dict[str, Any]:
        now = self.clock_ms() if now_utc_ms is None else now_utc_ms
        return self.monitor.evaluate(provider="tiingo_fx", symbol=symbol,
                                      now_utc_ms=now, session_state=session_state)

    def recent_events(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._last_events]
