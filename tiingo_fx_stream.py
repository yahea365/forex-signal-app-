#!/usr/bin/env python3
"""Resilient Tiingo FX WebSocket quote stream (experimental; no trading).

The module keeps only the newest valid EURUSD/GBPUSD top-of-book quote,
rejects out-of-order updates, reconnects with bounded exponential backoff,
and never logs or exposes the API token. It is intentionally independent of
FastAPI so it can be tested without network access.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
import threading
import time
from typing import Any, Callable

from tiingo_fx_adapter import (
    TiingoError,
    parse_websocket_message,
    websocket_subscribe_message,
)

WS_URL = "wss://api.tiingo.com/fx"


class TiingoFxStream:
    def __init__(
        self,
        token: str | None = None,
        on_quote: Callable[[str, dict[str, Any]], None] | None = None,
        *,
        stale_after_seconds: float = 30.0,
        backoff_initial_seconds: float = 1.0,
        backoff_max_seconds: float = 30.0,
        websocket_app_factory: Callable[..., Any] | None = None,
        on_connection: Callable[[bool], None] | None = None,
    ) -> None:
        self._token = token if token is not None else os.environ.get("TIINGO_API_TOKEN", "")
        self._on_quote = on_quote
        self._on_connection = on_connection
        self._stale_after = max(1.0, float(stale_after_seconds))
        self._backoff_initial = max(0.1, float(backoff_initial_seconds))
        self._backoff_max = max(self._backoff_initial, float(backoff_max_seconds))
        self._factory = websocket_app_factory
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._app: Any = None
        self._quotes: dict[str, dict[str, Any]] = {}
        self._connected = False
        self._last_message_at: str | None = None
        self._last_error: str | None = None
        self._reconnect_count = 0

    def start(self) -> None:
        if not self._token or not self._token.strip():
            raise TiingoError("TIINGO_API_TOKEN is not configured")
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="tiingo-fx-ws", daemon=True)
            self._thread.start()

    def stop(self, join_timeout: float = 3.0) -> None:
        self._stop.set()
        with self._lock:
            app = self._app
            thread = self._thread
        if app is not None:
            try:
                app.close()
            except Exception:
                pass
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=max(0.0, join_timeout))

    def _make_app(self):
        factory = self._factory
        if factory is None:
            try:
                import websocket
            except ImportError as exc:
                raise TiingoError("websocket-client dependency is not installed") from exc
            factory = websocket.WebSocketApp
        return factory(
            WS_URL,
            on_open=self._on_open,
            on_message=self._on_message,
            on_error=self._on_error,
            on_close=self._on_close,
        )

    def _run(self) -> None:
        delay = self._backoff_initial
        while not self._stop.is_set():
            try:
                app = self._make_app()
                with self._lock:
                    self._app = app
                # run_forever returns on close; errors are recorded by callbacks.
                app.run_forever(ping_interval=20, ping_timeout=10)
            except Exception as exc:
                with self._lock:
                    self._last_error = f"stream failure: {type(exc).__name__}"
            finally:
                was_connected = False
                with self._lock:
                    was_connected = self._connected
                    self._connected = False
                    self._app = None
                if was_connected:
                    self._notify_connection(False)
            if self._stop.is_set():
                break
            with self._lock:
                self._reconnect_count += 1
            self._stop.wait(delay)
            delay = min(self._backoff_max, delay * 2.0)

    def _on_open(self, app: Any) -> None:
        try:
            app.send(__import__("json").dumps(websocket_subscribe_message(self._token)))
            with self._lock:
                self._connected = True
                self._last_error = None
            self._notify_connection(True)
        except Exception as exc:
            with self._lock:
                self._last_error = f"subscribe failed: {type(exc).__name__}"
            self._notify_connection(False)
            try:
                app.close()
            except Exception:
                pass

    def _notify_connection(self, connected: bool) -> None:
        if self._on_connection is None:
            return
        try:
            self._on_connection(connected)
        except Exception:
            with self._lock:
                self._last_error = "connection observer callback failed"

    def _on_message(self, app: Any, message: str | bytes) -> None:
        try:
            updates = parse_websocket_message(message)
        except TiingoError as exc:
            with self._lock:
                self._last_error = str(exc)
            return
        if not updates:
            return
        now = datetime.now(timezone.utc).isoformat()
        accepted: list[tuple[str, dict[str, Any]]] = []
        with self._lock:
            for symbol, quote in updates.items():
                previous = self._quotes.get(symbol)
                if previous and int(quote["ts"]) <= int(previous["ts"]):
                    continue
                self._quotes[symbol] = dict(quote)
                accepted.append((symbol, dict(quote)))
            if accepted:
                self._last_message_at = now
                self._last_error = None
        if self._on_quote:
            for symbol, quote in accepted:
                try:
                    self._on_quote(symbol, quote)
                except Exception:
                    # Consumer failures must not kill the feed loop.
                    with self._lock:
                        self._last_error = "quote consumer callback failed"

    def _on_error(self, app: Any, error: Any) -> None:
        # Do not stringify arbitrary library errors: they may contain request details.
        with self._lock:
            was_connected = self._connected
            self._last_error = f"websocket error: {type(error).__name__}"
            self._connected = False
        if was_connected:
            self._notify_connection(False)

    def _on_close(self, app: Any, status_code: Any, message: Any) -> None:
        with self._lock:
            was_connected = self._connected
            self._connected = False
        if was_connected:
            self._notify_connection(False)

    def latest_quotes(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {symbol: dict(quote) for symbol, quote in self._quotes.items()}

    def status(self, now_ms: int | None = None) -> dict[str, Any]:
        now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
        with self._lock:
            quotes = {symbol: dict(quote) for symbol, quote in self._quotes.items()}
            connected = self._connected
            last_message = self._last_message_at
            last_error = self._last_error
            reconnects = self._reconnect_count
        quote_status = {}
        for symbol in ("EURUSD", "GBPUSD"):
            quote = quotes.get(symbol)
            age_ms = now_ms - int(quote["ts"]) if quote else None
            quote_status[symbol] = {
                "received": quote is not None,
                "age_ms": age_ms,
                "fresh": age_ms is not None and 0 <= age_ms <= self._stale_after * 1000,
                "source": quote.get("source") if quote else None,
            }
        return {
            "connected": connected,
            "last_message_at": last_message,
            "reconnect_count": reconnects,
            "last_error": last_error,
            "quotes": quote_status,
        }
