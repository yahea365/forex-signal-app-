#!/usr/bin/env python3
"""Rate-limited Tiingo FX candle refresh worker; never synthesizes missing bars."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
import threading
import time
from typing import Any, Callable

from tiingo_fx_adapter import (
    SYMBOLS, TiingoError, _aggregate, _fetch_bars, _normalize_direct,
)

DEFAULT_REFRESH_SECONDS = 900  # 4 REST candle calls per refresh = about 16/hour.


def fetch_candle_sets(
    token: str,
    *,
    now_ms: int | None = None,
    history_days_m5: int = 7,
    history_days_d1: int = 180,
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Fetch M5 and D1 from Tiingo, derive M15/H1/H4 only from complete M5."""
    if not token or not token.strip():
        raise TiingoError("TIINGO_API_TOKEN is not configured")
    if history_days_m5 < 2 or history_days_d1 < 60:
        raise TiingoError("candle history window is too short")
    now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
    m5_start = (now - timedelta(days=history_days_m5)).date().isoformat()
    d1_start = (now - timedelta(days=history_days_d1)).date().isoformat()
    end_date = (now + timedelta(days=1)).date().isoformat()
    result: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for symbol, ticker in SYMBOLS.items():
        m5_raw = _fetch_bars(token, ticker, "5min", m5_start, end_date)
        d1_raw = _fetch_bars(token, ticker, "1day", d1_start, end_date)
        result[symbol] = {
            "M5": _normalize_direct(m5_raw, "M5", now_ms),
            "M15": _aggregate(m5_raw, "M5", "M15", now_ms),
            "H1": _aggregate(m5_raw, "M5", "H1", now_ms),
            "H4": _aggregate(m5_raw, "M5", "H4", now_ms),
            "D1": _normalize_direct(d1_raw, "D1", now_ms),
        }
    return result


class TiingoCandleManager:
    """Refresh historical candles on a conservative schedule, retaining last good data."""
    def __init__(
        self,
        token: str | None = None,
        on_candles: Callable[[dict[str, dict[str, list[dict[str, Any]]]]], None] | None = None,
        *,
        refresh_seconds: float = DEFAULT_REFRESH_SECONDS,
        fetcher: Callable[..., Any] = fetch_candle_sets,
    ) -> None:
        self._token = token if token is not None else os.environ.get("TIINGO_API_TOKEN", "")
        self._on_candles = on_candles
        self._refresh_seconds = max(60.0, float(refresh_seconds))
        self._fetcher = fetcher
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._candles: dict[str, dict[str, list[dict[str, Any]]]] = {}
        self._last_success_at: str | None = None
        self._last_error: str | None = None
        self._refresh_count = 0

    def start(self) -> None:
        if not self._token.strip():
            raise TiingoError("TIINGO_API_TOKEN is not configured")
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="tiingo-fx-candles", daemon=True)
            self._thread.start()

    def stop(self, join_timeout: float = 3.0) -> None:
        self._stop.set()
        with self._lock:
            thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=max(0.0, join_timeout))

    def refresh_once(self) -> dict[str, dict[str, list[dict[str, Any]]]]:
        candles = self._fetcher(self._token)
        # Do not publish partial/empty pair structures as a successful refresh.
        if set(candles) != set(SYMBOLS):
            raise TiingoError("candle refresh did not include both supported pairs")
        for symbol in SYMBOLS:
            frames = candles[symbol]
            if set(frames) != {"M5", "M15", "H1", "H4", "D1"}:
                raise TiingoError(f"incomplete timeframe set for {symbol}")
            if not all(isinstance(frames[tf], list) for tf in frames):
                raise TiingoError(f"invalid candle list for {symbol}")
        copied = {s: {tf: [dict(row) for row in rows] for tf, rows in frames.items()}
                  for s, frames in candles.items()}
        with self._lock:
            self._candles = copied
            self._last_success_at = datetime.now(timezone.utc).isoformat()
            self._last_error = None
            self._refresh_count += 1
        if self._on_candles:
            self._on_candles(copied)
        return copied

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.refresh_once()
            except Exception as exc:
                # Preserve last good candles; error text is type-only and cannot leak token.
                with self._lock:
                    self._last_error = f"candle refresh failed: {type(exc).__name__}"
            if self._stop.wait(self._refresh_seconds):
                break

    def latest_candles(self) -> dict[str, dict[str, list[dict[str, Any]]]]:
        with self._lock:
            return {s: {tf: [dict(row) for row in rows] for tf, rows in frames.items()}
                    for s, frames in self._candles.items()}

    def status(self) -> dict[str, Any]:
        with self._lock:
            candles = self._candles
            return {
                "started": bool(self._thread and self._thread.is_alive()),
                "refresh_seconds": self._refresh_seconds,
                "refresh_count": self._refresh_count,
                "last_success_at": self._last_success_at,
                "last_error": self._last_error,
                "timeframes": {s: {tf: len(rows) for tf, rows in frames.items()}
                               for s, frames in candles.items()},
            }
