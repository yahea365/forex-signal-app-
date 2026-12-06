"""Step 42: fail-closed orchestration of feed bridge, lifecycle, health and retries.

This coordinator does not create sockets or claim that a provider is live. The
transport owner must explicitly report connection transitions and heartbeats;
quote health must be assessed from caller-supplied, independently sourced data.
No output from this module authorizes signals or orders.
"""
from __future__ import annotations

from typing import Any, Callable

from live_feed_contract_step39 import EventType, FeedEvent, SessionState
from live_feed_health_step38 import LiveFeedHealthMonitor
from feed_reconnect_policy_step41 import FeedReconnectPolicy
from tiingo_feed_bridge_step40 import TiingoFeedBridge


class LiveFeedRuntimeCoordinator:
    """Coordinate one provider/symbol transport lifecycle and quote-quality gate."""

    def __init__(
        self,
        *,
        symbol: str,
        bridge: TiingoFeedBridge | None = None,
        reconnect_policy: FeedReconnectPolicy | None = None,
        health_monitor: LiveFeedHealthMonitor | None = None,
        clock_ms: Callable[[], int] | None = None,
    ) -> None:
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("symbol is required")
        self.symbol = symbol.strip().upper()
        self.bridge = bridge or TiingoFeedBridge(clock_ms=clock_ms)
        self.reconnect_policy = reconnect_policy or FeedReconnectPolicy()
        self.health_monitor = health_monitor or LiveFeedHealthMonitor()
        self.clock_ms = clock_ms or self.bridge.clock_ms
        self._event_counter = 0
        self._transport_connected: bool | None = None
        self._connected_since_ms: int | None = None
        self._stable_reset_done = False
        self._last_retry_decision: dict[str, Any] | None = None

    def _now(self) -> int:
        value = self.clock_ms()
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("clock_ms must return a non-negative integer")
        return value

    def transport_connected(self) -> dict[str, Any]:
        now = self._now()
        if self._transport_connected is not True:
            self._connected_since_ms = now
            self._stable_reset_done = False
        self._transport_connected = True
        event_result = self.bridge.observe_connection(True, symbol=self.symbol)
        return {"transport_connected": True, "event": event_result,
                "health_verified": False, "signal_eligible": False}

    def transport_failed(self, *, retryable: bool = True) -> dict[str, Any]:
        if not isinstance(retryable, bool):
            raise ValueError("retryable must be boolean")
        self._transport_connected = False
        self._connected_since_ms = None
        self._stable_reset_done = False
        event_result = self.bridge.observe_connection(False, symbol=self.symbol)
        retry = self.reconnect_policy.on_failure(retryable=retryable)
        self._last_retry_decision = dict(retry)
        return {"transport_connected": False, "event": event_result,
                "retry": retry, "signal_eligible": False}

    def heartbeat(self, *, source_timestamp_utc_ms: int | None = None) -> dict[str, Any]:
        if self._transport_connected is not True:
            raise RuntimeError("heartbeat rejected while transport is not explicitly connected")
        now = self._now()
        source_ts = now if source_timestamp_utc_ms is None else source_timestamp_utc_ms
        self._event_counter += 1
        event = FeedEvent(
            schema_version="1.0", event_id=f"runtime-heartbeat-{self._event_counter}",
            provider="tiingo_fx", symbol=self.symbol, event_type=EventType.HEARTBEAT,
            source_timestamp_utc_ms=source_ts, received_at_utc_ms=now, connected=True,
        )
        result = self.bridge.monitor.ingest(event)
        return {**result, "signal_eligible": False}

    def quote(self, quote: dict[str, Any]) -> dict[str, Any]:
        if self._transport_connected is not True:
            raise RuntimeError("quote rejected until transport connection is explicitly confirmed")
        return self.bridge.on_quote(self.symbol, quote)

    def evaluate(
        self,
        *,
        session_state: SessionState = SessionState.UNKNOWN,
        independent_observations: list[dict[str, Any]] | None = None,
        now_utc_ms: int | None = None,
    ) -> dict[str, Any]:
        now = self._now() if now_utc_ms is None else now_utc_ms
        if isinstance(now, bool) or not isinstance(now, int) or now < 0:
            raise ValueError("now_utc_ms must be a non-negative integer")

        lifecycle = self.bridge.evaluate(symbol=self.symbol, now_utc_ms=now,
                                         session_state=session_state)
        if (self._transport_connected is True and self._connected_since_ms is not None
                and not self._stable_reset_done):
            duration = max(0, now - self._connected_since_ms)
            if self.reconnect_policy.on_stable_connection(connected_duration_ms=duration):
                self._stable_reset_done = True

        if independent_observations is None:
            quote_health: dict[str, Any] = {
                "status": "WAIT", "reason": "INDEPENDENT_QUOTE_OBSERVATIONS_REQUIRED",
                "signal_eligible": False,
            }
        else:
            quote_health = self.health_monitor.evaluate(independent_observations,
                                                         now_utc_ms=now)

        ready = lifecycle["status"] == "CONNECTED" and quote_health["status"] == "HEALTHY"
        status = "HEALTHY" if ready else "WAIT"
        return {
            "schema_version": "1.0",
            "symbol": self.symbol,
            "status": status,
            "lifecycle": lifecycle,
            "quote_health": quote_health,
            "reconnect": self.reconnect_policy.snapshot(),
            "last_retry_decision": self._last_retry_decision,
            "stable_connection_reset_applied": self._stable_reset_done,
            "signal_eligible": False,
            "execution_enabled": False,
            "is_live": False,
            "interpretation": (
                "Orchestration result only. Transport callbacks and supplied observations "
                "are not independent proof of provider authenticity or production readiness."
            ),
        }
