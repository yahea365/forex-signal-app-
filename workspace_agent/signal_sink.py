"""Authenticated service-only relay to ELIA QUANT's V4 research scan; no order execution."""
from __future__ import annotations

import json
import math
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from typing import Callable


class SignalSinkError(RuntimeError):
    """Sanitized failure while requesting ELIA QUANT core signal analysis."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _safe_open(request, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)


def fetch_elia_quant_signals(
    url: str,
    token: str,
    *,
    timeout: float = 25.0,
    opener: Callable | None = None,
) -> dict:
    """Trigger the existing authenticated ELIA QUANT scan and read ACTIVE cards only."""
    parsed = urlsplit(str(url or "").strip())
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path != "/api/research-agent/scan" or parsed.query or parsed.fragment):
        raise ValueError("Signal relay URL must be the exact HTTPS ELIA QUANT research-agent scan route.")
    if not token or not str(token).strip():
        raise ValueError("ELIA QUANT research-agent service token is required.")
    request = Request(url, data=b"", headers={
        "Accept": "application/json",
        "X-Elia-Research-Agent": str(token).strip(),
    }, method="POST")
    try:
        with (opener or _safe_open)(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise SignalSinkError("ELIA QUANT scan response exceeded the size limit.")
            if status != 200:
                raise SignalSinkError(f"ELIA QUANT scan returned HTTP {status}.")
            payload = json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        raise SignalSinkError(f"ELIA QUANT scan rejected the request (HTTP {exc.code}).") from None
    except (URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SignalSinkError(f"ELIA QUANT scan request failed ({type(exc).__name__}).") from None

    if not isinstance(payload, dict) or not isinstance(payload.get("summary"), dict):
        raise SignalSinkError("ELIA QUANT scan response contract is incomplete.")
    if payload.get("execution_enabled") is not False:
        raise SignalSinkError("ELIA QUANT did not explicitly confirm that execution is disabled.")
    raw_cards = payload.get("signal_cards")
    if not isinstance(raw_cards, list):
        raise SignalSinkError("ELIA QUANT V4 signal-card list is missing.")
    generated_at = payload.get("generated_at_ms")
    try:
        generated_at_ms = int(generated_at)
    except (TypeError, ValueError, OverflowError):
        generated_at_ms = 0

    symbols: dict[str, dict] = {}
    created = []
    for item in raw_cards:
        if not isinstance(item, dict) or item.get("execution_enabled") is not False:
            continue
        signal_id = str(item.get("signal_id") or "").strip()
        symbol = str(item.get("symbol") or "").upper()
        side = str(item.get("direction") or "").upper()
        meta_state = str(item.get("meta_state") or "").upper()
        if (not signal_id or symbol not in {"EURUSD", "GBPUSD", "USDJPY"}
                or side not in {"BUY", "SELL"} or meta_state != "ACTIVE"):
            continue
        try:
            entry = float(item.get("entry"))
            stop = float(item.get("stop_loss"))
            targets = [float(value) for value in (item.get("take_profits") or [])]
        except (TypeError, ValueError, OverflowError):
            continue
        if (not math.isfinite(entry) or not math.isfinite(stop) or not targets
                or any(not math.isfinite(value) for value in targets)):
            continue
        bounds = {"EURUSD": (0.5, 2.0), "GBPUSD": (0.5, 3.0), "USDJPY": (50.0, 300.0)}[symbol]
        if any(value < bounds[0] or value > bounds[1] for value in [entry, stop, *targets]):
            continue
        if side == "BUY" and not (stop < entry and all(value > entry for value in targets)):
            continue
        if side == "SELL" and not (stop > entry and all(value < entry for value in targets)):
            continue
        card = {
            "signal_id": signal_id,
            "symbol": symbol,
            "engine": "ELIA QUANT V4",
            "cycle": str(item.get("horizon") or "SCALP"),
            "horizon": str(item.get("horizon") or "SCALP"),
            "direction": side,
            "entry": entry,
            "stop_loss": stop,
            "take_profits": targets,
            "score": item.get("score"),
            "meta_state": meta_state,
            "reason_codes": item.get("reason_codes") or [],
            "warnings": item.get("warnings") or [],
            "created_ms": item.get("signal_candle_ts") or generated_at_ms,
            "confidence_label": "سیگنال ACTIVE موتور اصلی ELIA QUANT؛ امتیاز فنی احتمال برد نیست",
            "execution_enabled": False,
        }
        created.append(card)
        symbols.setdefault(symbol, {"signals": []})["signals"].append(card)

    audit = payload.get("audit") if isinstance(payload.get("audit"), dict) else {}
    ui_result = payload.get("ui_result") if isinstance(payload.get("ui_result"), dict) else {}
    return {
        "status": str(ui_result.get("status") or payload.get("status") or ("SIGNALS" if created else "WAIT")),
        "engine_version": str(payload.get("strategy_version") or "ELIA QUANT V4"),
        "generated_at": generated_at_ms,
        "summary": payload["summary"],
        "symbols": symbols,
        "signal_cards": created,
        "audit": {"new_signal_events": int(audit.get("new_signal_events") or 0),
                  "created_signals": created},
        "execution_enabled": False,
        "source": payload.get("source") or "ELIA QUANT V4 + Meta-Controller",
    }
