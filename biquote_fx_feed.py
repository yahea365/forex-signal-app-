"""Keyless BiQuote FX quotes and closed OHLC feed; read-only, no orders."""
from __future__ import annotations
from datetime import datetime, timezone
from threading import Event, RLock, Thread
from typing import Any, Callable
import time
import httpx

BASE = "https://biquote.io"
SYMBOLS = ("EURUSD", "GBPUSD", "USDJPY")
PIP_SIZE = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}
PRICE_BOUNDS = {"EURUSD": (0.5, 2.0), "GBPUSD": (0.5, 3.0), "USDJPY": (50.0, 300.0)}
MAX_SPREAD_PIPS = {"EURUSD": 2.0, "GBPUSD": 2.5, "USDJPY": 3.0}
FRAMES = {"M5": ("5m", 300_000), "M15": ("15m", 900_000),
          "H1": ("1h", 3_600_000), "H4": ("4h", 14_400_000),
          "D1": ("1d", 86_400_000)}


def _timestamp(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return None
        return int(dt.astimezone(timezone.utc).timestamp() * 1000)
    except ValueError:
        return None


class BiQuoteFxFeed:
    """Poll a bounded symbol subset; partial history never discards valid series."""

    def __init__(
        self,
        on_quote: Callable[[str, dict[str, Any]], None],
        on_candles: Callable[[dict[str, dict[str, list[dict[str, Any]]]]], None],
        http_client: Any | None = None,
        timeout: float = 7.0,
        quote_interval: float = 15.0,
        candle_interval: float = 300.0,
        symbols: tuple[str, ...] = SYMBOLS,
    ):
        requested = tuple(dict.fromkeys(str(s).upper() for s in symbols))
        if not requested or any(s not in SYMBOLS for s in requested):
            raise ValueError("BiQuote FX feed supports only EURUSD, GBPUSD and USDJPY.")
        self.symbols = requested
        self.http = http_client or httpx.Client(timeout=timeout)
        self.owns_http = http_client is None
        self.timeout = timeout
        self.quote_interval = max(10.0, quote_interval)
        self.candle_interval = max(60.0, candle_interval)
        self.on_quote = on_quote
        self.on_candles = on_candles
        self.stop_event = Event()
        self.thread = None
        self.lock = RLock()
        self.last_quote_at = None
        self.last_candle_at = None
        self.last_error = None
        self.last_warnings: list[str] = []
        self.quote_count = 0
        self.candle_count = 0
        self.started = False

    def _get_json(self, url: str, params: dict | None = None):
        response = self.http.get(
            url, params=params, headers={"Accept": "application/json"}, timeout=self.timeout
        )
        if response.status_code != 200:
            raise RuntimeError(f"BiQuote HTTP {response.status_code}")
        return response.json()

    def refresh_quotes(self, now_ms: int | None = None):
        now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
        for symbol in self.symbols:
            try:
                quote_data = self._get_json(
                    f"{BASE}/api/{symbol}", {"allowStale": "false"}
                )
                if not isinstance(quote_data, dict):
                    raise ValueError("invalid quote")
                stamp = _timestamp(quote_data.get("timestamp") or quote_data.get("lastQuoteAt"))
                bid, ask = float(quote_data.get("bid")), float(quote_data.get("ask"))
                age = quote_data.get("quoteAgeSeconds")
                pip = PIP_SIZE[symbol]
                spread_pips = (ask - bid) / pip if ask >= bid > 0 else float("inf")
                lower, upper = PRICE_BOUNDS[symbol]
                if (
                    stamp is None or bid <= 0 or ask < bid
                    or not lower <= bid <= upper or not lower <= ask <= upper
                    or spread_pips > MAX_SPREAD_PIPS[symbol]
                    or quote_data.get("stale") is True
                    or quote_data.get("marketState") != "open"
                    or now_ms - stamp < 0 or now_ms - stamp > 30_000
                    or (isinstance(age, (int, float)) and age > 30)
                    or not isinstance(quote_data.get("source"), str)
                    or not quote_data["source"].strip()
                ):
                    raise ValueError("quote stale, closed, outside price/spread bounds, or unattributed")
                quote = {
                    "bid": bid, "ask": ask, "ts": stamp,
                    "source": "BiQuote:" + quote_data["source"],
                    "provider": "BiQuote", "market_state": quote_data.get("marketState"),
                    "spread_pips": round(spread_pips, 3), "pip_size": pip,
                }
                self.on_quote(symbol, quote)
                with self.lock:
                    self.last_quote_at = now_ms
                    self.quote_count += 1
                    self.last_error = None
            except Exception as exc:
                with self.lock:
                    self.last_error = f"{symbol}: {type(exc).__name__}"

    def refresh_candles(self, now_ms: int | None = None):
        now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
        result: dict[str, dict[str, list[dict[str, Any]]]] = {}
        warnings: list[str] = []
        for symbol in self.symbols:
            for timeframe, (interval, duration) in FRAMES.items():
                try:
                    body = self._get_json(
                        f"{BASE}/api/{symbol}/ohlc",
                        {"interval": interval, "limit": 500 if timeframe == "D1" else 200},
                    )
                    rows = body.get("bars") if isinstance(body, dict) else None
                    if not isinstance(rows, list):
                        raise ValueError("missing bars")
                    cleaned: dict[int, dict[str, Any]] = {}
                    lower, upper = PRICE_BOUNDS[symbol]
                    for row in rows:
                        if not isinstance(row, dict) or row.get("isOpen") is True or row.get("complete") is False:
                            continue
                        stamp = _timestamp(row.get("openTime") or row.get("timestamp") or row.get("ts"))
                        try:
                            open_, high, low, close = (
                                float(row[key]) for key in ("open", "high", "low", "close")
                            )
                        except (KeyError, TypeError, ValueError, OverflowError):
                            continue
                        if (
                            stamp is None or stamp + duration > now_ms
                            or any(not lower <= value <= upper for value in (open_, high, low, close))
                            or not (0 < low <= min(open_, close) <= max(open_, close) <= high)
                        ):
                            continue
                        cleaned[stamp] = {
                            "ts": stamp, "open": open_, "high": high, "low": low,
                            "close": close, "complete": True, "source": "BiQuote OHLC",
                        }
                    candles = [cleaned[key] for key in sorted(cleaned)]
                    if len(candles) < 60:
                        raise ValueError(f"only {len(candles)} valid closed candles")
                    result.setdefault(symbol, {})[timeframe] = candles[-500:]
                except Exception as exc:
                    warnings.append(f"{symbol}_{timeframe}:{type(exc).__name__}")
        if not result:
            raise RuntimeError("BiQuote returned no valid closed candle series.")
        self.on_candles(result)
        with self.lock:
            self.last_candle_at = now_ms
            self.candle_count += 1
            self.last_warnings = warnings
            self.last_error = None if not warnings else ";".join(warnings[:8])
        return result

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self.stop_event.clear()
            self.started = True
            self.thread = Thread(target=self._run, name="biquote-fx-feed", daemon=True)
            self.thread.start()

    def _refresh_candles_safe(self):
        try:
            self.refresh_candles()
        except Exception as exc:
            with self.lock:
                self.last_error = f"candles: {type(exc).__name__}"

    def _run(self):
        last_candles = 0.0
        while not self.stop_event.is_set():
            self.refresh_quotes()
            now = time.monotonic()
            if now - last_candles >= self.candle_interval:
                Thread(
                    target=self._refresh_candles_safe,
                    name="biquote-fx-candles",
                    daemon=True,
                ).start()
                last_candles = now
            self.stop_event.wait(self.quote_interval)
        with self.lock:
            self.started = False

    def stop(self, join_timeout: float = 3.0):
        self.stop_event.set()
        with self.lock:
            thread = self.thread
        if thread and thread.is_alive() and thread is not __import__("threading").current_thread():
            thread.join(timeout=join_timeout)
        if self.owns_http:
            try:
                self.http.close()
            except Exception:
                pass

    def status(self):
        with self.lock:
            return {
                "provider": "BiQuote FX", "configured": True,
                "symbols": list(self.symbols),
                "started": bool(self.thread and self.thread.is_alive()),
                "connected": self.last_quote_at is not None
                    and int(time.time() * 1000) - self.last_quote_at <= 30_000,
                "last_quote_at": self.last_quote_at,
                "last_candle_at": self.last_candle_at,
                "quote_count": self.quote_count,
                "candle_refresh_count": self.candle_count,
                "last_error": self.last_error,
                "last_warnings": list(self.last_warnings),
                "api_key_exposed": False,
            }
