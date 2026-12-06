"""Step 39: normalized provider events, heartbeat and session-aware feed state.

This module is deliberately transport-agnostic: adapters translate provider
messages into FeedEvent objects. It never opens sockets and never authorizes
signals or orders. A market-closed result is possible only when an independent,
trusted session-calendar input explicitly says CLOSED.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from math import isfinite
from typing import Any


class EventType(str, Enum):
    QUOTE = "QUOTE"
    HEARTBEAT = "HEARTBEAT"
    CONNECTION = "CONNECTION"


class SessionState(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class FeedEvent:
    schema_version: str
    event_id: str
    provider: str
    symbol: str
    event_type: EventType
    source_timestamp_utc_ms: int
    received_at_utc_ms: int
    connected: bool
    bid: float | None = None
    ask: float | None = None
    sequence: int | None = None

    def validate(self) -> None:
        if self.schema_version != "1.0":
            raise ValueError("unsupported schema_version")
        for name in ("event_id", "provider", "symbol"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if not isinstance(self.event_type, EventType):
            raise ValueError("event_type must be EventType")
        for name in ("source_timestamp_utc_ms", "received_at_utc_ms"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if not isinstance(self.connected, bool):
            raise ValueError("connected must be boolean")
        if self.event_type is EventType.QUOTE:
            for name in ("bid", "ask"):
                value = getattr(self, name)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value <= 0:
                    raise ValueError(f"{name} must be a finite positive price")
            if self.bid > self.ask:
                raise ValueError("bid cannot exceed ask")
        if self.sequence is not None and (isinstance(self.sequence, bool) or not isinstance(self.sequence, int) or self.sequence < 0):
            raise ValueError("sequence must be a non-negative integer")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        result = asdict(self)
        result["event_type"] = self.event_type.value
        return result


@dataclass(frozen=True)
class FeedLifecycleThresholds:
    heartbeat_timeout_ms: int = 15_000
    max_event_age_ms: int = 30_000

    def validate(self) -> None:
        for name in ("heartbeat_timeout_ms", "max_event_age_ms"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")


class FeedLifecycleMonitor:
    """Evaluate one provider/symbol stream using explicit heartbeat and session evidence."""

    def __init__(self, thresholds: FeedLifecycleThresholds | None = None):
        self.thresholds = thresholds or FeedLifecycleThresholds()
        self.thresholds.validate()
        self._last_heartbeat: dict[tuple[str, str], int] = {}
        self._last_event: dict[tuple[str, str], int] = {}
        self._last_quote: dict[tuple[str, str], int] = {}
        self._connected: dict[tuple[str, str], bool] = {}
        self._last_sequence: dict[tuple[str, str], int] = {}

    def ingest(self, event: FeedEvent) -> dict[str, Any]:
        event.validate()
        key = (event.provider, event.symbol.upper())
        if event.received_at_utc_ms < self._last_event.get(key, -1):
            raise ValueError("event receipt time regression")
        warnings: list[str] = []
        if event.sequence is not None:
            previous_seq = self._last_sequence.get(key)
            if previous_seq is not None and event.sequence <= previous_seq:
                warnings.append("SEQUENCE_NOT_INCREASING")
            else:
                self._last_sequence[key] = event.sequence
        self._last_event[key] = event.received_at_utc_ms
        self._connected[key] = event.connected
        if event.event_type is EventType.HEARTBEAT and event.connected:
            self._last_heartbeat[key] = event.received_at_utc_ms
        elif event.event_type is EventType.QUOTE and event.connected:
            self._last_quote[key] = event.received_at_utc_ms
        elif event.event_type is EventType.CONNECTION and not event.connected:
            self._connected[key] = False
        return {"accepted": True, "provider": event.provider,
                "symbol": event.symbol.upper(), "event_type": event.event_type.value,
                "warnings": warnings}

    def evaluate(self, *, provider: str, symbol: str, now_utc_ms: int,
                 session_state: SessionState = SessionState.UNKNOWN) -> dict[str, Any]:
        if not isinstance(provider, str) or not provider.strip() or not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("provider and symbol are required")
        if isinstance(now_utc_ms, bool) or not isinstance(now_utc_ms, int) or now_utc_ms < 0:
            raise ValueError("now_utc_ms must be a non-negative integer")
        if not isinstance(session_state, SessionState):
            raise ValueError("session_state must be SessionState")
        key = (provider, symbol.upper())
        heartbeat = self._last_heartbeat.get(key)
        last_event = self._last_event.get(key)
        last_quote = self._last_quote.get(key)
        connected = self._connected.get(key, False)
        heartbeat_age = None if heartbeat is None else now_utc_ms - heartbeat
        event_age = None if last_event is None else now_utc_ms - last_event
        quote_age = None if last_quote is None else now_utc_ms - last_quote

        # Explicit calendar closure takes precedence over missing market ticks,
        # but not over an explicitly disconnected transport.
        if not connected and key in self._connected:
            status, reason = "DISCONNECTED", "TRANSPORT_DISCONNECTED"
        elif session_state is SessionState.CLOSED:
            status, reason = "MARKET_CLOSED", "SESSION_CALENDAR_CLOSED"
        elif heartbeat is None:
            status, reason = "WAIT", "HEARTBEAT_NOT_YET_OBSERVED"
        elif heartbeat_age < 0:
            status, reason = "WAIT", "HEARTBEAT_TIMESTAMP_IN_FUTURE"
        elif heartbeat_age > self.thresholds.heartbeat_timeout_ms:
            status, reason = "DISCONNECTED", "HEARTBEAT_TIMEOUT"
        elif quote_age is None and session_state is SessionState.OPEN:
            status, reason = "DEGRADED", "NO_QUOTE_OBSERVED_IN_OPEN_SESSION"
        elif quote_age is not None and quote_age > self.thresholds.max_event_age_ms and session_state is SessionState.OPEN:
            status, reason = "DEGRADED", "OPEN_SESSION_WITHOUT_RECENT_EVENT"
        elif session_state is SessionState.UNKNOWN:
            status, reason = "WAIT", "SESSION_STATE_UNKNOWN"
        else:
            status, reason = "CONNECTED", "HEARTBEAT_FRESH"

        return {"provider": provider, "symbol": symbol.upper(), "status": status,
                "reason": reason, "session_state": session_state.value,
                "last_heartbeat_received_at_utc_ms": heartbeat,
                "heartbeat_age_ms": heartbeat_age, "last_event_received_at_utc_ms": last_event,
                "event_age_ms": event_age, "quote_age_ms": quote_age, "signal_eligible": False,
                "execution_enabled": False}
