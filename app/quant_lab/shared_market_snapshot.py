"""Read-only adapter for the ELIA QUANT shared market cache.

This is the only shared boundary between independent research modules.
It reads the in-process snapshot and never writes to the source cache.
"""
from __future__ import annotations
from typing import Any

def _shared_quant_snapshot(cache: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    try:
        if cache is None:
            from . import api as quant_api
            cache = getattr(quant_api, "_market_cache", {}) or {}
        source = cache.get("snapshot")
        report = cache.get("report") if isinstance(cache.get("report"), dict) else {}
        # Use the timestamp captured when this market snapshot was built.
        # cache.updated_at_ms may be refreshed by news-only updates and must
        # never be mistaken for a new market-data receive time.
        received = source.get("now_ms") if isinstance(source, dict) else None
        if (not isinstance(source, dict) or not isinstance(received, int)
                or isinstance(received, bool) or received <= 0):
            return None, {"state": "WAIT", "reason": "ELIA_QUANT_SHARED_SNAPSHOT_UNAVAILABLE",
                          "read_only": True, "execution_enabled": False}
        bars_root = source.get("bars") if isinstance(source.get("bars"), dict) else {}
        pair_bars = {symbol: (bars_root.get(symbol) or {}) for symbol in ("EURUSD", "GBPUSD")}
        quotes_root = source.get("quotes") if isinstance(source.get("quotes"), dict) else {}
        pair_quotes = {symbol: quotes_root[symbol] for symbol in ("EURUSD", "GBPUSD")
                       if isinstance(quotes_root.get(symbol), dict)}
        all_candles = report.get("candles") if isinstance(report.get("candles"), dict) else {}
        all_quotes = report.get("quotes") if isinstance(report.get("quotes"), dict) else {}
        candle_report = {symbol: all_candles.get(symbol, {}) for symbol in ("EURUSD", "GBPUSD")}
        quote_report = {symbol: all_quotes.get(symbol, {}) for symbol in ("EURUSD", "GBPUSD")}
        candles_ready = all(
            isinstance(pair_bars.get(symbol, {}).get(frame), list)
            and len(pair_bars.get(symbol, {}).get(frame)) >= 60
            for symbol in ("EURUSD", "GBPUSD")
            for frame in ("M5", "M15", "H1", "H4", "D1")
        )
        quotes_ready = all(
            symbol in pair_quotes and
            (quote_report.get(symbol) or {}).get("state") == "FRESH"
            for symbol in ("EURUSD", "GBPUSD")
        )
        normalized = {
            "provider": "ELIA_QUANT_SHARED_READ_ONLY",
            "snapshot_id": str(cache.get("updated_at_ms") or received),
            "received_at_ms": int(received),
            "quotes": pair_quotes,
            "bars": pair_bars,
            "dxy": source.get("dxy") if isinstance(source.get("dxy"), dict) else {},
            "news": source.get("news") if isinstance(source.get("news"), dict) else {},
            "data_valid": bool(quotes_ready and candles_ready),
            "execution_enabled": False,
            "read_only": True,
        }
        status = {
            "state": "READY" if normalized["data_valid"] else "PARTIAL",
            "provider": "ELIA_QUANT_SHARED_READ_ONLY",
            "quotes": quote_report,
            "candles": candle_report,
            "dxy": (report.get("context") or {}).get("dxy", {}).get("state", "unknown"),
            "news": (report.get("context") or {}).get("news", {}).get("state", "unknown"),
            "snapshot_id": normalized["snapshot_id"],
            "last_success_ms": received,
            "read_only": True,
            "execution_enabled": False,
        }
        return normalized, status
    except Exception as exc:
        return None, {"state": "WAIT", "reason": type(exc).__name__,
                      "read_only": True, "execution_enabled": False}


