"""Authenticated GET-only reader for ELIA QUANT's persisted new signal events."""
from __future__ import annotations
import json
import math
import time
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from typing import Callable


class SignalSinkError(RuntimeError):
    """Sanitized failure while reading ELIA QUANT signal events."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _safe_open(request, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)


def fetch_elia_quant_signals(
    url: str,
    token: str,
    *,
    timeout: float = 20.0,
    opener: Callable | None = None,
) -> dict:
    """Read the latest automatic scan; never triggers a scan or submits an order."""
    parsed = urlsplit(str(url or "").strip())
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path != "/api/quant/research-agent/signals" or parsed.query or parsed.fragment):
        raise ValueError("Signal reader URL must be the exact HTTPS ELIA QUANT signals route.")
    if not token or not str(token).strip():
        raise ValueError("ELIA QUANT research-agent token is required.")
    request = Request(url, headers={
        "Accept": "application/json",
        "X-Elia-Research-Agent": str(token).strip(),
    }, method="GET")
    opener = opener or _safe_open
    try:
        with opener(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise SignalSinkError("ELIA QUANT signal response exceeded the size limit.")
            if status != 200:
                raise SignalSinkError(f"ELIA QUANT signals returned HTTP {status}.")
            payload = json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        raise SignalSinkError(f"ELIA QUANT signals rejected the request (HTTP {exc.code}).") from None
    except (URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SignalSinkError(f"ELIA QUANT signal request failed ({type(exc).__name__}).") from None

    if not isinstance(payload, dict) or not isinstance(payload.get("summary"), dict):
        raise SignalSinkError("ELIA QUANT signal response contract is incomplete.")
    if payload.get("execution_enabled") is not False:
        raise SignalSinkError("ELIA QUANT response did not confirm execution is disabled.")
    lifecycle = payload.get("signal_lifecycle")
    if not isinstance(lifecycle, dict) or not isinstance(lifecycle.get("created", []), list):
        raise SignalSinkError("ELIA QUANT signal lifecycle is missing.")
    symbols: dict[str, dict] = {}
    created = []
    now_ms = int(time.time() * 1000)
    for item in lifecycle.get("created") or []:
        if not isinstance(item, dict):
            continue
        signal_id = str(item.get("id") or "").strip()
        symbol = str(item.get("symbol") or "").upper()
        side = str(item.get("direction") or "").upper()
        if not signal_id or symbol not in {"EURUSD", "GBPUSD", "USDJPY"} or side not in {"BUY", "SELL"}:
            continue
        raw_created = item.get("created_ms")
        try:
            if isinstance(raw_created, (int, float)):
                created_ms = int(raw_created)
            else:
                parsed = datetime.fromisoformat(str(raw_created).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    continue
                created_ms = int(parsed.timestamp() * 1000)
        except (TypeError, ValueError, OverflowError):
            continue
        age_ms = now_ms - created_ms
        if age_ms < -60_000 or age_ms > 300_000:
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
            "engine": str(item.get("engine") or item.get("cycle") or "ELIA QUANT"),
            "cycle": str(item.get("cycle") or "SCALP"),
            "horizon": str(item.get("horizon") or item.get("cycle") or item.get("engine") or "SCALP"),
            "direction": side,
            "entry": entry,
            "stop_loss": stop,
            "take_profits": targets,
            "score": item.get("score"),
            "meta_state": str(item.get("meta_state") or "ACTIVE"),
            "confidence_label": "سیگنال تأییدشده موتور اصلی؛ امتیاز فنی احتمال برد نیست",
            "created_ms": created_ms,
            "execution_enabled": False,
        }
        created.append(card)
        symbols.setdefault(symbol, {"signals": []})["signals"].append(card)
    return {
        "status": str(payload.get("state") or "WAIT"),
        "engine_version": "ELIA QUANT automatic eight-core",
        "generated_at": payload.get("updated_at_ms"),
        "summary": payload["summary"],
        "symbols": symbols,
        "signal_cards": created,
        "audit": {"new_signal_events": len(created), "created_signals": created},
        "execution_enabled": False,
        "source": payload.get("source") or "ELIA QUANT automatic signal lifecycle",
    }
