"""Independent, read-only market-data bridge for ELIA QUANT.

Market prices, closed OHLC candles, DXY and calendar data are sourced directly
from their providers. No ELIA TRADE service, token, broker route or order API
is required or called. Invalid or incomplete provider data remains unavailable.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
import os
import time
import threading
import json
from pathlib import Path

import httpx

SYMBOLS = ("EURUSD", "GBPUSD", "USDJPY")
PRIMARY_FX_SYMBOLS = ("EURUSD", "GBPUSD")
ACTIVE_FX_SYMBOLS = SYMBOLS
TIMEFRAMES = ("M5", "M15", "H1", "H4", "D1")
FRAME_MS = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000,
            "H4": 14_400_000, "D1": 86_400_000}

# The production read-only candle endpoint intentionally caps each request at
# 300 rows. The predictive AI needs at least 520 uninterrupted M15 candles.
# Keep a separate, persistent Dukascopy midpoint history for research models;
# live technical signals continue to use the same validated snapshot contract.
M15_HISTORY_PATH = Path(os.environ.get(
    "ELIA_QUANT_M15_HISTORY_CACHE", "/data/elia_quant_m15_history.json"))
M15_HISTORY_REFRESH_MS = 15 * 60 * 1000
_m15_history_cache: dict[str, Any] | None = None

M5_HISTORY_PATH = Path(os.environ.get(
    "ELIA_QUANT_M5_HISTORY_CACHE", "/data/elia_quant_m5_history.json"))
M5_HISTORY_REFRESH_MS = 5 * 60 * 1000
_m5_history_cache: dict[str, Any] | None = None
_m5_history_lock = threading.Lock()

# Reused process-wide so the provider's five-minute calendar cache survives
# market snapshot polling cycles. Tests and deployments may inject a client.
_biquote_calendar_client: Any | None = None

def refresh_biquote_calendar(force_refresh: bool = False) -> dict[str, Any]:
    """Fetch BiQuote calendar, optionally bypassing its five-minute cache."""
    global _biquote_calendar_client
    if _biquote_calendar_client is None:
        from biquote_calendar_client import BiQuoteCalendarClient
        _biquote_calendar_client = BiQuoteCalendarClient()
    now_ms = int(time.time() * 1000)
    try:
        return _biquote_calendar_client.fetch(now_ms=now_ms, force_refresh=force_refresh)
    except TypeError as exc:
        # Keep lightweight injected calendar providers compatible with the
        # documented fetch(now_ms=...) contract used by tests and adapters.
        if "force_refresh" not in str(exc):
            raise
        return _biquote_calendar_client.fetch(now_ms=now_ms)



def _load_m15_history_cache() -> dict[str, Any]:
    global _m15_history_cache
    if _m15_history_cache is not None:
        return _m15_history_cache
    try:
        saved = json.loads(M15_HISTORY_PATH.read_text(encoding="utf-8"))
        _m15_history_cache = saved if isinstance(saved, dict) else {}
    except (OSError, ValueError, TypeError):
        _m15_history_cache = {}
    return _m15_history_cache


def _refresh_predictive_m15_history(snapshot: dict[str, Any], now_ms: int,
                                    allow_remote: bool = True) -> dict[str, Any]:
    """Supplement the 300-bar mirror with cached real Dukascopy M15 history."""
    global _m15_history_cache
    cache = _load_m15_history_cache()
    updated = int(cache.get("updated_at_ms") or 0)
    last_attempt = int(cache.get("last_attempt_ms") or updated)
    cached_bars = cache.get("bars") if isinstance(cache.get("bars"), dict) else {}
    refreshed = False
    refresh_error = None
    if allow_remote and (not cache or now_ms - last_attempt >= M15_HISTORY_REFRESH_MS):
        try:
            try:
                from app.dukascopy_history_provider import fetch_dukascopy_m15
            except ImportError:
                from ..dukascopy_history_provider import fetch_dukascopy_m15
            downloaded = fetch_dukascopy_m15(days=10, now_ms=now_ms)
            accepted = {
                symbol: rows[-3000:]
                for symbol, rows in downloaded.items()
                if isinstance(rows, list) and len(rows) >= 520
            }
            if accepted:
                merged_cache = dict(cached_bars)
                merged_cache.update(accepted)
                cache = {"updated_at_ms": now_ms, "last_attempt_ms": now_ms,
                         "bars": merged_cache,
                         "source": "Dukascopy real tick midpoint, closed M15"}
                cached_bars = merged_cache
                refreshed = True
            else:
                cache = {**cache, "last_attempt_ms": now_ms,
                         "bars": cached_bars}
                refresh_error = "INSUFFICIENT_DUKASCOPY_HISTORY"
        except Exception as exc:
            cache = {**cache, "last_attempt_ms": now_ms,
                     "bars": cached_bars}
            refresh_error = type(exc).__name__
        _m15_history_cache = cache
        try:
            M15_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
            temporary = M15_HISTORY_PATH.with_suffix(M15_HISTORY_PATH.suffix + ".tmp")
            temporary.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            temporary.replace(M15_HISTORY_PATH)
        except OSError:
            refresh_error = refresh_error or "HISTORY_CACHE_WRITE_FAILED"

    details = {}
    bars_root = snapshot.setdefault("bars", {})
    for symbol in SYMBOLS:
        symbol_root = bars_root.setdefault(symbol, {})
        live = symbol_root.get("M15") if isinstance(symbol_root.get("M15"), list) else []
        history = cached_bars.get(symbol) if isinstance(cached_bars.get(symbol), list) else []
        by_ts = {}
        for row in history + live:
            try:
                ts = int(row["ts"])
                o, h, low, c = (float(row[k]) for k in ("open", "high", "low", "close"))
                if ts > 0 and 0 < low <= min(o, c) <= max(o, c) <= h:
                    by_ts[ts] = {"ts": ts, "open": o, "high": h, "low": low,
                                 "close": c, "complete": True}
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        combined = [by_ts[k] for k in sorted(by_ts)][-3000:]
        if combined:
            symbol_root["M15"] = combined
            # USDJPY fallback: aggregate genuine closed M15 bars into larger
            # frames only when every constituent candle is present and aligned.
            # No interpolation, forward-fill, or synthetic OHLC is permitted.
            if symbol == "USDJPY":
                for tf, factor in (("H1", 4), ("H4", 16), ("D1", 96)):
                    if symbol_root.get(tf):
                        continue
                    grouped: dict[int, list[dict[str, Any]]] = {}
                    width = factor * FRAME_MS["M15"]
                    for bar in combined:
                        bucket = (int(bar["ts"]) // width) * width
                        grouped.setdefault(bucket, []).append(bar)
                    aggregated = []
                    for bucket, group in sorted(grouped.items()):
                        group.sort(key=lambda x: int(x["ts"]))
                        if len(group) != factor:
                            continue
                        if any(int(group[i]["ts"]) - int(group[i-1]["ts"]) != FRAME_MS["M15"]
                               for i in range(1, len(group))):
                            continue
                        aggregated.append({
                            "ts": bucket, "open": group[0]["open"],
                            "high": max(x["high"] for x in group),
                            "low": min(x["low"] for x in group),
                            "close": group[-1]["close"], "complete": True,
                        })
                    if aggregated:
                        symbol_root[tf] = aggregated[-300:]
        details[symbol] = {
            "state": "READY" if len(combined) >= 520 else "INSUFFICIENT",
            "bars": len(combined),
            "source": "Dukascopy 45-day tick history + live provider M15" if history else "provider M15 only",
            "latest_bar_ts": combined[-1]["ts"] if combined else None,
        }
    return {"symbols": details, "cache_refreshed": refreshed,
            "cache_age_ms": max(0, now_ms - int(cache.get("updated_at_ms") or 0)),
            "refresh_error": refresh_error}



def _load_m5_history_cache() -> dict[str, Any]:
    global _m5_history_cache
    if _m5_history_cache is not None:
        return _m5_history_cache
    try:
        saved = json.loads(M5_HISTORY_PATH.read_text(encoding="utf-8"))
        _m5_history_cache = saved if isinstance(saved, dict) else {}
    except (OSError, ValueError, TypeError):
        _m5_history_cache = {}
    return _m5_history_cache


def _refresh_m5_history_unlocked(snapshot: dict[str, Any], now_ms: int,
                                 allow_remote: bool = True) -> dict[str, Any]:
    """Attach genuine closed Dukascopy M5 candles for EURUSD, GBPUSD and USDJPY."""
    global _m5_history_cache
    cache = _load_m5_history_cache()
    updated = int(cache.get("updated_at_ms") or 0)
    last_attempt = int(cache.get("last_attempt_ms") or updated)
    cached_root = cache.get("bars") if isinstance(cache.get("bars"), dict) else {}
    refreshed = False
    refresh_error = None

    if allow_remote and (not cache or now_ms - last_attempt >= M5_HISTORY_REFRESH_MS):
        try:
            try:
                from app.dukascopy_history_provider import fetch_dukascopy_m5
            except ImportError:
                from ..dukascopy_history_provider import fetch_dukascopy_m5
            downloaded = fetch_dukascopy_m5(days=1, symbols=("USDJPY",), now_ms=now_ms)
            merged_root = dict(cached_root)
            accepted_count = 0
            for symbol in SYMBOLS:
                rows = downloaded.get(symbol) if isinstance(downloaded, dict) else []
                if isinstance(rows, list) and len(rows) >= 20:
                    merged_root[symbol] = rows[-1200:]
                    accepted_count += 1
            cache = {**cache, "updated_at_ms": now_ms, "last_attempt_ms": now_ms,
                     "bars": merged_root,
                     "source": "Dukascopy real tick midpoint, closed M5"}
            cached_root = merged_root
            refreshed = accepted_count > 0
            if accepted_count == 0:
                refresh_error = "INSUFFICIENT_DUKASCOPY_M5_HISTORY"
        except Exception as exc:
            cache = {**cache, "last_attempt_ms": now_ms, "bars": cached_root}
            refresh_error = type(exc).__name__
        _m5_history_cache = cache
        try:
            M5_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
            temporary = M5_HISTORY_PATH.with_suffix(M5_HISTORY_PATH.suffix + ".tmp")
            temporary.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            temporary.replace(M5_HISTORY_PATH)
        except OSError:
            refresh_error = refresh_error or "M5_HISTORY_CACHE_WRITE_FAILED"

    details: dict[str, Any] = {}
    bars_root = snapshot.setdefault("bars", {})
    for symbol in SYMBOLS:
        symbol_root = bars_root.setdefault(symbol, {})
        cached = cached_root.get(symbol) if isinstance(cached_root.get(symbol), list) else []
        live = symbol_root.get("M5") if isinstance(symbol_root.get("M5"), list) else []
        by_ts: dict[int, dict[str, Any]] = {}
        for row in cached + live:
            try:
                ts = int(row["ts"])
                o, h, low, close = (float(row[k]) for k in ("open", "high", "low", "close"))
                if row.get("complete") is False or ts <= 0 or ts + FRAME_MS["M5"] > now_ms:
                    continue
                if 0 < low <= min(o, close) <= max(o, close) <= h:
                    by_ts[ts] = {"ts": ts, "open": o, "high": h, "low": low,
                                 "close": close, "complete": True}
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        combined = [by_ts[k] for k in sorted(by_ts)][-1200:]
        if combined:
            symbol_root["M5"] = combined
        latest_ts = int(combined[-1]["ts"]) if combined else 0
        age_ms = max(0, now_ms - (latest_ts + FRAME_MS["M5"])) if latest_ts else None
        ready = len(combined) >= 20 and age_ms is not None and age_ms <= 10 * 60 * 1000
        details[symbol] = {
            "state": "READY" if ready else "STALE" if combined else "UNAVAILABLE",
            "bars": len(combined),
            "source": "validated cached and live provider closed M5 bars" if combined else None,
            "latest_bar_ts": latest_ts or None,
            "age_ms": age_ms,
            "refresh_error": refresh_error,
        }
    return {
        "state": "READY" if all(x["state"] == "READY" for x in details.values()) else "PARTIAL",
        "symbols": details, "cache_refreshed": refreshed,
        "cache_age_ms": max(0, now_ms - int(cache.get("updated_at_ms") or 0)),
        "refresh_error": refresh_error,
    }


def _refresh_m5_history(snapshot: dict[str, Any], now_ms: int,
                        allow_remote: bool = True) -> dict[str, Any]:
    with _m5_history_lock:
        return _refresh_m5_history_unlocked(snapshot, now_ms, allow_remote=allow_remote)


def refresh_research_history_cache(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Refresh optional Dukascopy caches off the live quote/signal path."""
    now_ms = int(time.time() * 1000)
    m15 = _refresh_predictive_m15_history(snapshot, now_ms, allow_remote=True)
    m5 = _refresh_m5_history(snapshot, now_ms, allow_remote=True)
    return {
        "state": "READY" if (m15.get("cache_refreshed") or m5.get("cache_refreshed")) else "PARTIAL",
        "m15": {"cache_refreshed": m15.get("cache_refreshed"), "refresh_error": m15.get("refresh_error")},
        "m5": {"cache_refreshed": m5.get("cache_refreshed"), "refresh_error": m5.get("refresh_error")},
        "execution_enabled": False,
    }



def _timestamp(value: Any) -> int | None:
    """Normalize provider timestamps supplied as ISO text, seconds, or milliseconds."""
    if isinstance(value, (int, float)):
        try:
            numeric = int(value)
            if numeric <= 0:
                return None
            return numeric * 1000 if numeric < 100_000_000_000 else numeric
        except (TypeError, ValueError, OverflowError):
            return None
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    # Some OHLC APIs serialize Unix time as a numeric string.
    if raw.isdigit():
        return _timestamp(int(raw))
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return None
        return int(dt.timestamp() * 1000)
    except ValueError:
        return None



def _revalidate_snapshot_quotes(snapshot: dict[str, Any], report: dict[str, Any],
                                now_ms: int, max_age_ms: int = 90_000) -> int:
    """Recheck top-of-book quotes after all slow candle/history requests finish."""
    import math

    quotes = snapshot.get("quotes") if isinstance(snapshot.get("quotes"), dict) else {}
    statuses = report.setdefault("quotes", {})
    fresh = 0
    for symbol in list(quotes):
        quote = quotes.get(symbol)
        reason = None
        try:
            if not isinstance(quote, dict):
                raise ValueError("INVALID_QUOTE_OBJECT")
            bid, ask = float(quote.get("bid")), float(quote.get("ask"))
            ts = int(quote.get("ts"))
            age_ms = int(now_ms) - ts
            source = str(quote.get("source") or "").strip()
            if not (math.isfinite(bid) and math.isfinite(ask) and 0 < bid < ask):
                reason = "INVALID_BID_ASK"
            elif ts <= 0 or age_ms < 0:
                reason = "FUTURE_OR_INVALID_QUOTE_TIMESTAMP"
            elif age_ms > max_age_ms:
                reason = "QUOTE_EXPIRED_DURING_SNAPSHOT_BUILD"
            elif not source or source.lower() == "unknown":
                reason = "UNATTRIBUTED_QUOTE"
        except (TypeError, ValueError, OverflowError):
            age_ms = None
            reason = "INVALID_QUOTE_METADATA"
        if reason:
            quotes.pop(symbol, None)
            statuses[symbol] = {"state": "UNAVAILABLE", "reason": reason,
                                "age_ms": age_ms}
            continue
        quote["age_ms"] = age_ms
        statuses[symbol] = {**(statuses.get(symbol) or {}), "state": "FRESH",
                            "age_ms": age_ms, "source": source}
        fresh += 1
    snapshot["quotes"] = quotes
    return fresh


def _get_json(client: httpx.Client, url: str, params: dict | None = None,
              extra_headers: dict[str, str] | None = None,
              timeout_seconds: float | None = None) -> dict:
    headers = {"Accept": "application/json", **(extra_headers or {})}
    if timeout_seconds is None:
        response = client.get(url, params=params, headers=headers)
    else:
        response = client.get(url, params=params, headers=headers, timeout=timeout_seconds)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("provider returned a non-object JSON payload")
    return payload



def _merge_persisted_pair_candles(snapshot: dict[str, Any], report: dict[str, Any],
                                  now_ms: int) -> dict[str, Any]:
    """Persist validated OHLC history for every active FX symbol across holidays and feed outages."""
    cache_path = Path(os.environ.get(
        "ELIA_QUANT_FX_HISTORY_CACHE", "/data/elia_quant_fx_candle_history.json"))
    cache: dict[str, Any] = {}
    try:
        loaded = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            cache = loaded
    except (OSError, ValueError, TypeError):
        pass

    cached_root = cache.get("bars") if isinstance(cache.get("bars"), dict) else {}
    merged_root: dict[str, Any] = {}
    counts: dict[str, dict[str, int]] = {}
    for symbol in ACTIVE_FX_SYMBOLS:
        merged_root[symbol] = {}
        counts[symbol] = {}
        symbol_root = (snapshot.get("bars") or {}).get(symbol) or {}
        for timeframe in TIMEFRAMES:
            duration = FRAME_MS[timeframe]
            by_ts: dict[int, dict[str, Any]] = {}
            cached_rows = ((cached_root.get(symbol) or {}).get(timeframe) or [])
            live_rows = symbol_root.get(timeframe) if isinstance(symbol_root.get(timeframe), list) else []
            for row in list(cached_rows) + list(live_rows):
                if not isinstance(row, dict) or row.get("complete") is False:
                    continue
                try:
                    ts = int(row["ts"])
                    o, h, low, close = (float(row[k]) for k in ("open", "high", "low", "close"))
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
                if (ts <= 0 or ts + duration > now_ms
                        or not 0 < low <= min(o, close) <= max(o, close) <= h):
                    continue
                by_ts[ts] = {"ts": ts, "open": o, "high": h, "low": low,
                             "close": close, "complete": True}
            rows = [by_ts[k] for k in sorted(by_ts)][-500:]
            merged_root[symbol][timeframe] = rows
            counts[symbol][timeframe] = len(rows)
            snapshot.setdefault("bars", {}).setdefault(symbol, {})[timeframe] = rows
            if rows:
                report.setdefault("candles", {}).setdefault(symbol, {})[timeframe] = {
                    "state": "READY", "count": len(rows),
                    "source": "validated provider OHLC + persistent holiday history",
                    "last_bar_ts": rows[-1]["ts"],
                }

    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = cache_path.with_suffix(cache_path.suffix + ".tmp")
        temporary.write_text(json.dumps({
            "updated_at_ms": now_ms, "source": "validated closed provider OHLC",
            "bars": merged_root,
        }, ensure_ascii=False), encoding="utf-8")
        temporary.replace(cache_path)
    except OSError:
        pass
    return {"state": "READY" if any(n for frames in counts.values() for n in frames.values()) else "EMPTY",
            "counts": counts, "cache_path": str(cache_path)}

def _fetch_biquote_dxy(client: httpx.Client, now_ms: int) -> dict[str, Any]:
    """Return real DXY H1 candles from provider or persistent history, even while closed."""
    cache_path = Path(os.environ.get(
        "ELIA_QUANT_DXY_HISTORY_CACHE", "/data/elia_quant_dxy_h1_history.json"))
    cache: dict[str, Any] = {}
    try:
        loaded = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            cache = loaded
    except (OSError, ValueError, TypeError):
        pass

    by_ts: dict[int, dict[str, Any]] = {}
    for row in cache.get("bars", []) if isinstance(cache.get("bars"), list) else []:
        try:
            ts = int(row["ts"])
            o, h, low, close = (float(row[k]) for k in ("open", "high", "low", "close"))
            if ts > 0 and ts + 3_600_000 <= now_ms and 0 < low <= min(o, close) <= max(o, close) <= h:
                by_ts[ts] = {"ts": ts, "open": o, "high": h, "low": low, "close": close}
        except (KeyError, TypeError, ValueError, OverflowError):
            continue

    history_error = None
    try:
        history = _get_json(client, "https://biquote.io/api/DXY/ohlc",
                            {"interval": "1h", "limit": 300})
        raw_bars = history.get("bars")
        if not isinstance(raw_bars, list):
            raw_bars = history.get("candles")
        if not isinstance(raw_bars, list):
            raw_bars = history.get("data")
        if not isinstance(raw_bars, list):
            raise ValueError("DXY H1 candle payload is invalid")
        for row in raw_bars:
            if not isinstance(row, dict) or row.get("isOpen") is True or row.get("complete") is False:
                continue
            bar_ts = _timestamp(row.get("openTime") or row.get("timestamp") or row.get("ts") or row.get("time"))
            try:
                o, h, low, close = (float(row[k]) for k in ("open", "high", "low", "close"))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if (bar_ts and bar_ts + 3_600_000 <= now_ms
                    and 0 < low <= min(o, close) <= max(o, close) <= h):
                by_ts[bar_ts] = {"ts": bar_ts, "open": o, "high": h, "low": low, "close": close}
    except Exception as exc:
        history_error = type(exc).__name__

    bars = [by_ts[k] for k in sorted(by_ts)][-500:]
    cache_updated = bool(bars) and (not cache.get("bars") or bars[-1]["ts"] > int(cache.get("latest_bar_ts") or 0))
    if bars:
        cache_payload = {
            "updated_at_ms": now_ms if cache_updated else int(cache.get("updated_at_ms") or now_ms),
            "latest_bar_ts": bars[-1]["ts"],
            "source": "BiQuote genuine closed DXY H1 OHLC",
            "bars": bars,
        }
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = cache_path.with_suffix(cache_path.suffix + ".tmp")
            temporary.write_text(json.dumps(cache_payload, ensure_ascii=False), encoding="utf-8")
            temporary.replace(cache_path)
        except OSError:
            pass

    if not bars:
        raise ValueError(history_error or "DXY historical candles unavailable")

    tick_value = None
    tick_ts = None
    source_name = ""
    try:
        tick = _get_json(client, "https://biquote.io/api/DXY", {"allowStale": "false"})
        candidate_ts = _timestamp(tick.get("timestamp"))
        candidate_value = float(tick.get("mid"))
        candidate_source = str(tick.get("source") or "").strip()
        if (candidate_ts is not None and candidate_value > 0 and candidate_source
                and tick.get("stale") is not True and tick.get("marketState") == "open"
                and 0 <= now_ms - candidate_ts <= 120_000):
            tick_value, tick_ts, source_name = candidate_value, candidate_ts, candidate_source
    except (httpx.HTTPError, ValueError, TypeError, KeyError, OverflowError):
        pass

    closes = [x["close"] for x in bars]
    value = tick_value if tick_value is not None else closes[-1]

    def ema(values: list[float], period: int) -> float:
        k = 2.0 / (period + 1.0)
        result = values[0]
        for item in values[1:]:
            result = item * k + result * (1.0 - k)
        return result

    trend = "NEUTRAL"
    method = "BiQuote genuine H1 OHLC; history-only until a fresh spot quote is available"
    supports: list[dict[str, Any]] = []
    resistances: list[dict[str, Any]] = []
    if len(bars) >= 55:
        recent = bars[-80:]
        fast, slow = ema(closes[-80:], 20), ema(closes[-80:], 50)
        slope = closes[-1] - closes[-7]
        if fast > slow and slope > 0:
            trend = "BUY"
        elif fast < slow and slope < 0:
            trend = "SELL"
        method = "EMA20/EMA50 alignment + six-bar H1 close slope; local H1 swing pivots"
        pivots_low, pivots_high = [], []
        for i in range(2, len(recent) - 2):
            window = recent[i-2:i+3]
            if recent[i]["low"] <= min(x["low"] for x in window) and recent[i]["low"] < value:
                pivots_low.append(recent[i]["low"])
            if recent[i]["high"] >= max(x["high"] for x in window) and recent[i]["high"] > value:
                pivots_high.append(recent[i]["high"])
        supports = [{"name": f"S{i+1}", "value": round(level, 3)}
                    for i, level in enumerate(sorted(set(pivots_low), reverse=True)[:3])]
        resistances = [{"name": f"R{i+1}", "value": round(level, 3)}
                       for i, level in enumerate(sorted(set(pivots_high))[:3])]
        if not supports:
            supports = [{"name": "S1", "value": round(min(x["low"] for x in recent), 3)}]
        if not resistances:
            resistances = [{"name": "R1", "value": round(max(x["high"] for x in recent), 3)}]

    live = tick_value is not None
    return {
        "status": ("FRESH" if len(bars) >= 55 else "PARTIAL") if live else "HISTORY_ONLY",
        "value": value,
        "trend": trend,
        "source": "BiQuote:" + source_name if live else "BiQuote:historical H1 candles (last close)",
        "ts": tick_ts if live else bars[-1]["ts"],
        "timeframe": "H1",
        "method": method,
        "history_only": not live,
        "history_error": history_error,
        "change_pct": tick.get("dayDiffPercent") if live else None,
        "day_high": tick.get("high") if live else None,
        "day_low": tick.get("low") if live else None,
        "supports": supports,
        "resistances": resistances,
        "history_bars": len(bars),
        "bars": bars[-300:],
        "execution_enabled": False,
    }

def _fetch_biquote_fx_candles(client: httpx.Client, symbol: str,
                                timeframe: str, now_ms: int,
                                timeout_seconds: float | None = None) -> list[dict[str, Any]]:
    """Fetch real, closed OHLC candles directly from BiQuote; never synthesize gaps."""
    intervals = {"M5": "5m", "M15": "15m", "H1": "1h", "H4": "4h", "D1": "1d"}
    duration = FRAME_MS[timeframe]
    payload = _get_json(client, f"https://biquote.io/api/{symbol}/ohlc",
                        {"interval": intervals[timeframe], "limit": 200},
                        timeout_seconds=timeout_seconds)
    rows = payload.get("bars")
    if not isinstance(rows, list):
        raise ValueError("BiQuote OHLC payload has no bars array")
    clean: dict[int, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("isOpen") is True or row.get("complete") is False:
            continue
        ts = _timestamp(row.get("openTime") or row.get("timestamp") or row.get("ts") or row.get("time"))
        try:
            o, h, low, close = (float(row[k]) for k in ("open", "high", "low", "close"))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        import math
        if (ts is None or ts <= 0 or ts + duration > now_ms
                or not all(math.isfinite(v) for v in (o, h, low, close))
                or not 0 < low <= min(o, close) <= max(o, close) <= h):
            continue
        clean[ts] = {"ts": ts, "open": o, "high": h, "low": low,
                     "close": close, "complete": True}
    result = [clean[k] for k in sorted(clean)]
    if len(result) < 60:
        raise ValueError(f"BiQuote {symbol} {timeframe}: fewer than 60 valid closed candles")
    return result[-200:]


def _fetch_swissquote_usdjpy_quote(client: httpx.Client, now_ms: int) -> dict[str, Any]:
    """Fetch a fresh USDJPY bid/ask from Swissquote's public BBO feed."""
    response = client.get(
        "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/USD/JPY",
        headers={"Accept": "application/json"},
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("Swissquote BBO response is not a list")
    candidates = []
    import math
    for row in payload:
        if not isinstance(row, dict):
            continue
        topology = row.get("topo") if isinstance(row.get("topo"), dict) else {}
        platform = str(topology.get("platform") or "UNKNOWN").strip()
        server = str(topology.get("server") or "UNKNOWN").strip()
        profiles = row.get("spreadProfilePrices")
        if not isinstance(profiles, list):
            continue
        # Public Swissquote variants place the source timestamp either on the
        # row or on each spreadProfilePrices entry; prefer the profile timestamp.
        # Standard is preferred; Premium/Prime are fallbacks when Standard is absent.
        ordered = sorted(
            (item for item in profiles if isinstance(item, dict)),
            key=lambda item: (
                0 if str(item.get("spreadProfile") or "").lower() == "standard" else
                1 if str(item.get("spreadProfile") or "").lower() == "premium" else
                2 if str(item.get("spreadProfile") or "").lower() == "prime" else 3
            ),
        )
        for profile in ordered:
            ts = _timestamp(profile.get("ts") or profile.get("timestamp")
                            or row.get("ts") or row.get("timestamp"))
            if ts is None:
                continue
            age_ms = int(now_ms) - ts
            if age_ms < 0 or age_ms > 30_000:
                continue
            try:
                bid, ask = float(profile.get("bid")), float(profile.get("ask"))
            except (TypeError, ValueError, OverflowError):
                continue
            if not (math.isfinite(bid) and math.isfinite(ask) and 30 <= bid < ask <= 300):
                continue
            profile_name = str(profile.get("spreadProfile") or "DEFAULT").strip()
            platform_rank = 1 if platform.upper() == "MT5" else 0
            candidates.append((ts, platform_rank, profile_name, platform, server, bid, ask))
            break
    if not candidates:
        raise ValueError("Swissquote has no fresh, valid USDJPY bid/ask")
    ts, _rank, profile_name, platform, server, bid, ask = max(
        candidates, key=lambda item: (item[0], item[1])
    )
    return {
        "symbol": "USDJPY", "bid": bid, "ask": ask, "ts": ts,
        "source": f"Swissquote:{platform}/{server}/{profile_name}",
        "provider": "Swissquote", "market_state": "open",
        "spread_pips": round((ask - bid) / 0.01, 3),
    }


def _fetch_biquote_usdjpy_quote(client: httpx.Client, now_ms: int) -> dict[str, Any]:
    """Fetch a fresh, attributed USDJPY top-of-book quote from BiQuote."""
    payload = _get_json(client, "https://biquote.io/api/USDJPY", {"allowStale": "false"})
    ts = _timestamp(payload.get("timestamp") or payload.get("lastQuoteAt"))
    bid, ask = float(payload.get("bid")), float(payload.get("ask"))
    import math
    source = str(payload.get("source") or "").strip()
    symbol = str(payload.get("symbol") or "USDJPY").upper().replace("/", "")
    age_ms = None if ts is None else int(now_ms) - ts
    try:
        provider_age_ms = float(payload.get("quoteAgeSeconds")) * 1000
    except (TypeError, ValueError, OverflowError):
        provider_age_ms = None
    if (symbol != "USDJPY" or ts is None or not math.isfinite(bid) or not math.isfinite(ask)
            or bid < 30 or ask > 300 or ask <= bid or payload.get("stale") is True
            or payload.get("marketState") != "open" or age_ms is None
            or age_ms < 0 or age_ms > 30_000 or not source
            or (provider_age_ms is not None and
                (not math.isfinite(provider_age_ms) or provider_age_ms < 0 or provider_age_ms > 30_000))):
        raise ValueError("USDJPY BiQuote tick is stale, mismatched, or invalid")
    return {
        "symbol": "USDJPY", "bid": bid, "ask": ask, "ts": ts,
        "source": "BiQuote:" + source, "provider": "BiQuote",
        "market_state": "open", "spread_pips": round((ask - bid) / 0.01, 3),
    }


def build_readonly_snapshot() -> dict[str, Any]:
    """Collect independently sourced quotes, closed candles and market context."""
    now_ms = int(time.time() * 1000)
    snapshot: dict[str, Any] = {
        "bars": {s: {tf: [] for tf in TIMEFRAMES} for s in SYMBOLS},
        "quotes": {},
        "dxy": {"status": "unknown", "trend": "UNKNOWN"},
        "news": {"status": "unknown", "events": []},
        "rate_differentials": {},
        "now_ms": now_ms,
        "source": "INDEPENDENT_PROVIDER_FEEDS",
    }
    report: dict[str, Any] = {
        "state": "PARTIAL", "source": "BiQuote + Dukascopy",
        "read_only": True, "write_requests": 0,
        "candles": {}, "quotes": {"USDJPY": {
            "state": "UNAVAILABLE",
            "reason": "NO_VALIDATED_TOP_OF_BOOK_PROVIDER",
        }}, "context": {},
        "execution_enabled": False,
        "elia_trade_dependency": False,

    }
    timeout = httpx.Timeout(12.0, connect=5.0)
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        for symbol in ACTIVE_FX_SYMBOLS:
            report["candles"][symbol] = {}
            for timeframe in TIMEFRAMES:
                try:
                    clean = _fetch_biquote_fx_candles(client, symbol, timeframe,
                                                       int(time.time() * 1000))
                    source = "BiQuote closed OHLC"
                except Exception as direct_exc:
                    report["candles"][symbol][timeframe] = {
                        "state": "UNAVAILABLE", "count": 0,
                        "reason": type(direct_exc).__name__,
                    }
                    continue
                snapshot["bars"][symbol][timeframe] = clean
                report["candles"][symbol][timeframe] = {
                    "state": "READY", "count": len(clean),
                    "source": source, "last_bar_ts": clean[-1]["ts"],
                }

        # DXY is fetched independently from the same read-only BiQuote feed.
        # ELIA TRADE's legacy market-context route is not guaranteed to expose DXY.
        try:
            snapshot["dxy"] = _fetch_biquote_dxy(client, int(time.time() * 1000))
            report["context"]["dxy"] = {
                "state": snapshot["dxy"].get("status"),
                "source": snapshot["dxy"].get("source"),
                "ts": snapshot["dxy"].get("ts"),
                "value": snapshot["dxy"].get("value"),
                "trend": snapshot["dxy"].get("trend"),
                "timeframe": snapshot["dxy"].get("timeframe"),
                "history_bars": snapshot["dxy"].get("history_bars"),
            }
        except Exception as exc:
            snapshot["dxy"] = {"status": "UNAVAILABLE", "trend": "UNKNOWN",
                               "reason": type(exc).__name__}
            report["context"]["dxy"] = {"state": "UNAVAILABLE",
                                        "reason": type(exc).__name__}

        # ELIA TRADE's public status endpoint intentionally omits raw bid/ask.
        # Obtain a fresh, attributed top-of-book quote via its keyless BiQuote
        # fallback provider; reject stale, closed, or unattributed responses.
        for symbol in PRIMARY_FX_SYMBOLS:
            try:
                q = _get_json(client, f"https://biquote.io/api/{symbol}",
                              {"allowStale": "false"})
                ts = _timestamp(q.get("timestamp") or q.get("lastQuoteAt"))
                bid, ask = float(q.get("bid")), float(q.get("ask"))
                import math
                quote_now_ms = int(time.time() * 1000)
                if (ts is None or not math.isfinite(bid) or not math.isfinite(ask)
                        or bid <= 0 or ask <= bid or q.get("stale") is True
                        or q.get("marketState") != "open" or not 0 <= quote_now_ms-ts <= 30_000
                        or not str(q.get("source") or "").strip()):
                    raise ValueError("quote stale, closed, or unattributed")
                quote = {"bid": bid, "ask": ask, "ts": ts,
                         "source": "BiQuote:" + str(q["source"]),
                         "provider": "BiQuote", "market_state": "open",
                         "spread_pips": round((ask-bid)/(0.01 if symbol.endswith("JPY") else 0.0001), 3)}
                snapshot["quotes"][symbol] = quote
                report["quotes"][symbol] = {
                    "state": "FRESH", "age_ms": quote_now_ms-ts,
                    "spread_pips": quote["spread_pips"], "source": quote["source"]}
            except Exception as exc:
                report["quotes"][symbol] = {"state": "UNAVAILABLE",
                                            "reason": type(exc).__name__}

        # BiQuote is the primary top-of-book source for all active symbols.
        # If USDJPY is not active there, fall back to genuine Dukascopy bid/ask ticks.
        jpy_quote = None
        quote_error = None
        try:
            jpy_quote = _fetch_biquote_usdjpy_quote(client, int(time.time() * 1000))
        except Exception as biquote_exc:
            quote_error = f"BIQUOTE_{type(biquote_exc).__name__}"
        if jpy_quote is None:
            try:
                jpy_quote = _fetch_swissquote_usdjpy_quote(client, int(time.time() * 1000))
                quote_error = None
            except Exception as swissquote_exc:
                quote_error = f"SWISSQUOTE_{type(swissquote_exc).__name__}"
        if jpy_quote is None:
            try:
                try:
                    from app.dukascopy_history_provider import fetch_dukascopy_latest_quote
                except ImportError:
                    from ..dukascopy_history_provider import fetch_dukascopy_latest_quote
                jpy_quote = fetch_dukascopy_latest_quote(
                    symbol="USDJPY", now_ms=int(time.time() * 1000), max_age_ms=90_000
                )
            except Exception as dukascopy_exc:
                quote_error = f"DUKASCOPY_{type(dukascopy_exc).__name__}"
        if jpy_quote:
            snapshot["quotes"]["USDJPY"] = jpy_quote
            report["quotes"]["USDJPY"] = {
                "state": "FRESH", "age_ms": max(0, int(time.time() * 1000) - int(jpy_quote["ts"])),
                "spread_pips": jpy_quote["spread_pips"], "source": jpy_quote["source"],
            }
            report["candles"].setdefault("USDJPY", {})
            for timeframe in TIMEFRAMES:
                if snapshot["bars"]["USDJPY"].get(timeframe):
                    continue
                try:
                    clean = _fetch_biquote_fx_candles(
                        client, "USDJPY", timeframe, int(time.time() * 1000),
                        timeout_seconds=3.0,
                    )
                    snapshot["bars"]["USDJPY"][timeframe] = clean
                    report["candles"]["USDJPY"][timeframe] = {
                        "state": "READY", "count": len(clean),
                        "source": "BiQuote optional closed OHLC",
                        "last_bar_ts": clean[-1]["ts"],
                    }
                except Exception as candle_exc:
                    report["candles"]["USDJPY"][timeframe] = {
                        "state": "UNAVAILABLE", "count": 0,
                        "reason": type(candle_exc).__name__,
                    }
        else:
            report["quotes"]["USDJPY"] = {
                "state": "UNAVAILABLE", "reason": quote_error or "NO_FRESH_USDJPY_TICK_WITHIN_90S",
            }

        # The market context is independent: DXY above and the
        # BiQuote calendar fallback below; no ELIA TRADE endpoint is queried.
        report.setdefault("context", {}).setdefault("news", {
            "state": "PENDING_INDEPENDENT_CALENDAR",
            "source": "BiQuote Economic Calendar",
            "coverage_complete": False,
        })

    # Independent calendar fallback: the mirror may have no configured Finance Calendar
    # key or may return an incomplete schedule. Reuse a process-wide client so its
    # five-minute cache and quota protection survive polling cycles.
    try:
        fallback_news = refresh_biquote_calendar()
        fallback_events = fallback_news.get("events") if isinstance(fallback_news, dict) else []
        current_news = snapshot.get("news") if isinstance(snapshot.get("news"), dict) else {}
        current_events = current_news.get("events") if isinstance(current_news.get("events"), list) else []
        fallback_has_events = isinstance(fallback_events, list) and len(fallback_events) > 0
        fallback_complete = (
            isinstance(fallback_news, dict)
            and fallback_news.get("status") == "available"
            and bool(fallback_news.get("coverage_complete"))
            and fallback_news.get("truncated") is not True
            and fallback_has_events
        )
        fallback_used = bool(
            fallback_has_events and
            (current_news.get("status") != "clear" or not current_events)
        )
        if fallback_used:
            fallback_news = dict(fallback_news)
            # Display every validated release even when one calendar endpoint
            # is unavailable. Partial data is never represented as complete.
            fallback_news["status"] = "available" if fallback_complete else "unknown"
            fallback_news["coverage_complete"] = bool(fallback_complete)
            fallback_news["fallback_used"] = True
            fallback_news["advisory_only"] = True
            fallback_news["full_pair_gate_clear"] = False
            snapshot["news"] = fallback_news
            report.setdefault("context", {})["news"] = {
                "state": "ADVISORY_COMPLETE" if fallback_complete else "ADVISORY_PARTIAL",
                "source": fallback_news.get("source"),
                "event_count": len(fallback_events),
                "coverage_complete": bool(fallback_complete),
                "fallback_used": True, "gate_clear": False,
            }
        report.setdefault("context", {})["news_fallback"] = {
            "state": fallback_news.get("status", "unknown") if isinstance(fallback_news, dict) else "unknown",
            "source": fallback_news.get("source") if isinstance(fallback_news, dict) else None,
            "event_count": len(fallback_events) if isinstance(fallback_events, list) else 0,
            "coverage_complete": bool(fallback_news.get("coverage_complete")) if isinstance(fallback_news, dict) else False,
            "gate_clear": False,
            "used": fallback_used,
        }
    except Exception as exc:
        report.setdefault("context", {})["news_fallback"] = {
            "state": "UNAVAILABLE", "reason": type(exc).__name__, "used": False,
        }

    _merge_persisted_pair_candles(snapshot, report, int(time.time() * 1000))

    # Fast cache-only attach here. Network history backfills are performed
    # after the live snapshot has already been published and scanned.
    history_now_ms = int(time.time() * 1000)
    report["predictive_history"] = _refresh_predictive_m15_history(
        snapshot, history_now_ms, allow_remote=False
    )
    report["m5_history"] = _refresh_m5_history(
        snapshot, history_now_ms, allow_remote=False
    )
    for symbol in SYMBOLS:
        for tf in TIMEFRAMES:
            rows = ((snapshot.get("bars") or {}).get(symbol) or {}).get(tf)
            if rows and report.get("candles", {}).get(symbol, {}).get(tf, {}).get("state") != "READY":
                report.setdefault("candles", {}).setdefault(symbol, {})[tf] = {
                    "state": "READY", "count": len(rows),
                    "source": "validated persistent or provider closed candles",
                    "last_bar_ts": rows[-1].get("ts"),
                }

    # Revalidate quotes at the end: sequential candle/calendar/history calls can
    # make a quote stale after its initial provider-response check.
    snapshot["now_ms"] = int(time.time() * 1000)
    _revalidate_snapshot_quotes(snapshot, report, snapshot["now_ms"])

    # All three symbols are active signal pairs. USDJPY shares the same
    # quote/candle readiness contract; no stale or synthetic fallback.
    required_timeframes = [
        (sym, tf) for sym in ACTIVE_FX_SYMBOLS for tf in TIMEFRAMES
    ]
    candle_ready = sum(
        1 for sym, tf in required_timeframes
        if report["candles"].get(sym, {}).get(tf, {}).get("state") == "READY"
    )
    quote_ready_symbols = [sym for sym in SYMBOLS
                           if report["quotes"].get(sym, {}).get("state") == "FRESH"]
    quotes_ready = len(quote_ready_symbols)
    report["quote_ready_symbols"] = quote_ready_symbols
    report["fresh_quotes_by_symbol"] = {
        sym: report["quotes"].get(sym, {}).get("state") == "FRESH" for sym in SYMBOLS
    }
    report["ready_timeframes"] = candle_ready
    report["total_timeframes"] = len(required_timeframes)
    report["optional_timeframes"] = []
    report["optional_ready_timeframes"] = 0
    report["fresh_quotes"] = quotes_ready
    active_quotes_ready = sum(1 for sym in ACTIVE_FX_SYMBOLS
                               if report["quotes"].get(sym, {}).get("state") == "FRESH")
    report["primary_quotes_ready"] = sum(1 for sym in PRIMARY_FX_SYMBOLS
                                          if report["quotes"].get(sym, {}).get("state") == "FRESH")
    report["active_quotes_ready"] = active_quotes_ready
    report["active_symbols"] = list(ACTIVE_FX_SYMBOLS)
    report["state"] = "READY" if candle_ready == len(required_timeframes) and active_quotes_ready == len(ACTIVE_FX_SYMBOLS) else "PARTIAL"
    report["snapshot_created_at"] = snapshot["now_ms"]
    report["note"] = ("قیمت و کندل از BiQuote، تاریخچه تکمیلی از Dukascopy؛ "
                      "هیچ وابستگی یا درخواست شبکه‌ای به ELIA TRADE وجود ندارد. داده ناقص مصنوعی تکمیل نمی‌شود.")
    return {"state": report["state"], "snapshot": snapshot, "report": report}
