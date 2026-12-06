"""Step 43: bind the existing Tiingo WebSocket transport to the fail-closed runtime.

This adapter wires explicit transport callbacks and quote messages into the
Step 42 coordinator. It deliberately does NOT convert WebSocket ping/pong into
an application heartbeat, and it cannot establish two-source independence.
A separate trusted provider heartbeat and independent second quote source are
still required before lifecycle/quality can be HEALTHY.
"""
from __future__ import annotations

from typing import Any, Callable
import time

from live_feed_contract_step39 import SessionState
from live_feed_runtime_coordinator_step42 import LiveFeedRuntimeCoordinator
from tiingo_fx_stream import TiingoFxStream
from independent_quote_ingress_step44 import IndependentQuoteIngress
from live_quote_pair_gate_step45 import LiveQuotePairGate


class TiingoRuntimeAdapter:
    def __init__(
        self,
        *,
        symbol: str,
        stream: TiingoFxStream | None = None,
        stream_factory: Callable[..., TiingoFxStream] = TiingoFxStream,
        coordinator: LiveFeedRuntimeCoordinator | None = None,
    ) -> None:
        normalized = symbol.strip().upper() if isinstance(symbol, str) else ""
        if normalized not in {"EURUSD", "GBPUSD"}:
            raise ValueError("symbol must be EURUSD or GBPUSD")
        self.symbol = normalized
        self.coordinator = coordinator or LiveFeedRuntimeCoordinator(symbol=normalized)
        self._last_quote_result: dict[str, Any] | None = None
        self._last_tiingo_observation: dict[str, Any] | None = None
        self._last_transport_result: dict[str, Any] | None = None
        self._callback_errors = 0
        self.independent_ingress = IndependentQuoteIngress(symbol=normalized)
        self.pair_gate = LiveQuotePairGate(symbol=normalized)
        self.stream = stream or stream_factory(
            on_quote=self._on_quote,
            on_connection=self._on_connection,
        )
        # If a caller injects an existing stream, wire callbacks without
        # replacing unrelated configuration such as its token or WS factory.
        if stream is not None:
            self.stream._on_quote = self._on_quote
            self.stream._on_connection = self._on_connection

    def _on_connection(self, connected: bool) -> None:
        try:
            if connected:
                self._last_transport_result = self.coordinator.transport_connected()
            else:
                self._last_transport_result = self.coordinator.transport_failed(retryable=True)
        except Exception:
            self._callback_errors += 1

    def _on_quote(self, symbol: str, quote: dict[str, Any]) -> None:
        if symbol.upper() != self.symbol:
            return
        try:
            self._last_quote_result = self.coordinator.quote(quote)
            self._last_tiingo_observation = {
                "symbol": self.symbol,
                "source": "tiingo_fx",
                "source_timestamp_utc_ms": int(quote["ts"]),
                "received_at_utc_ms": int(time.time() * 1000),
                "connected": True,
                "bid": float(quote["bid"]),
                "ask": float(quote["ask"]),
            }
        except Exception:
            self._callback_errors += 1

    def start(self) -> None:
        self.stream.start()

    def stop(self) -> None:
        self.stream.stop()

    def observe_provider_heartbeat(self, *, source_timestamp_utc_ms: int) -> dict[str, Any]:
        """Accept only an explicitly observed provider-level heartbeat timestamp."""
        return self.coordinator.heartbeat(source_timestamp_utc_ms=source_timestamp_utc_ms)

    def add_independent_observation(self, observation: dict[str, Any]) -> dict[str, Any]:
        """Validate and stage an externally sourced quote; identity is not authenticated."""
        return self.independent_ingress.add(observation)

    def remove_independent_source(self, source: str) -> bool:
        return self.independent_ingress.remove(source)

    def evaluate(self, *, session_state: SessionState = SessionState.UNKNOWN,
                 now_utc_ms: int | None = None) -> dict[str, Any]:
        external = self.independent_ingress.observations()
        observations = ([dict(self._last_tiingo_observation)] + external
                        if self._last_tiingo_observation is not None and external else None)
        result = self.coordinator.evaluate(
            session_state=session_state,
            independent_observations=observations,
            now_utc_ms=now_utc_ms,
        )
        pair_report = self.pair_gate.evaluate(observations or [], now_utc_ms=(
            int(time.time() * 1000) if now_utc_ms is None else now_utc_ms
        ))
        result["pair_readiness"] = pair_report
        if pair_report["status"] != "HEALTHY":
            result["status"] = "WAIT"
            result["signal_eligible"] = False
        result["transport_status"] = self.stream.status(now_ms=now_utc_ms)
        result["adapter"] = {
            "provider": "tiingo_fx",
            "symbol": self.symbol,
            "last_transport_callback": self._last_transport_result,
            "last_quote_accepted": self._last_quote_result,
            "callback_errors": self._callback_errors,
            "provider_heartbeat_observed": bool(
                result["lifecycle"].get("last_heartbeat_received_at_utc_ms") is not None
            ),
            "independent_source_count": len(external),
            "source_ingress": self.independent_ingress.snapshot(),
        }
        # Fail closed: adapter wiring alone is never live-production or signal authorization.
        result["is_live"] = False
        result["signal_eligible"] = False
        result["execution_enabled"] = False
        return result
