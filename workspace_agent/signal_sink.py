"""Scoped trigger for ELIA QUANT's existing V4 scan; never places orders."""
from __future__ import annotations

import hashlib
import json
import math
import time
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
    now_ms: int | None = None,
) -> dict:
    """Run the exact service-token POST route and return only explicit ACTIVE cards.

    The API credential is scoped server-side to POST /api/research-agent/scan.
    The API invokes ELIA QUANT's existing V4 engines and persists signal events.
    This adapter cannot access accounts, brokers, settings or order execution.
    """
    parsed = urlsplit(str(url or "").strip())
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path != "/api/research-agent/scan" or parsed.query or parsed.fragment):
        raise ValueError("Signal sink URL must be the exact HTTPS POST research-agent scan route.")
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

    if not isinstance(payload, dict) or payload.get("execution_enabled") is not False:
        raise SignalSinkError("ELIA QUANT scan did not explicitly confirm that execution is disabled.")
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        summary = (payload.get("ui_result") or {}).get("summary")
    if not isinstance(summary, dict):
        raise SignalSinkError("ELIA QUANT scan response is missing its summary.")
    try:
        generated_ms = int(payload.get("generated_at_ms") or (payload.get("ui_result") or {}).get("generated_at_ms"))
    except (TypeError, ValueError, OverflowError):
        generated_ms = 0
    now = int(time.time() * 1000) if now_ms is None else int(now_ms)
    if generated_ms <= 0 or generated_ms > now + 60_000 or now - generated_ms > 300_000:
        raise SignalSinkError("ELIA QUANT scan result is stale or has an invalid timestamp.")

    raw_cards = payload.get("signal_cards")
    if not isinstance(raw_cards, list):
        raw_cards = []
    created = []
    symbols: dict[str, dict] = {}
    for item in raw_cards:
        if not isinstance(item, dict) or item.get("execution_enabled") is True:
            continue
        symbol = str(item.get("symbol") or "").upper()
        if symbol not in {"EURUSD", "GBPUSD", "USDJPY"}:
            continue
        meta_state = str(item.get("meta_state") or "").upper()
        if meta_state != "ACTIVE":
            continue
        side = str(item.get("direction") or "").upper()
        horizon = str(item.get("horizon") or "SCALP").upper()
        if side not in {"BUY", "SELL"} or horizon not in {"SCALP", "SWING", "MULTI_DAY", "REVERSAL"}:
            continue
        try:
            entry = float(item.get("entry"))
            stop = float(item.get("stop_loss"))
            targets = [float(value) for value in (item.get("take_profits") or [])]
        except (TypeError, ValueError, OverflowError):
            continue
        if not targets or not all(math.isfinite(x) for x in [entry, stop, *targets]):
            continue
        bounds = {"EURUSD": (0.5, 2.0), "GBPUSD": (0.5, 3.0), "USDJPY": (50.0, 300.0)}[symbol]
        if any(value < bounds[0] or value > bounds[1] for value in [entry, stop, *targets]):
            continue
        if side == "BUY" and not (stop < entry and all(value > entry for value in targets)):
            continue
        if side == "SELL" and not (stop > entry and all(value < entry for value in targets)):
            continue
        signal_id = str(item.get("signal_id") or "").strip()
        if not signal_id:
            identity = {
                "symbol": symbol, "horizon": horizon, "direction": side,
                "entry": entry, "stop_loss": stop, "take_profits": targets,
            }
            signal_id = "v4:" + hashlib.sha256(
                json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
        card = {
            "signal_id": signal_id,
            "symbol": symbol,
            "engine": "ELIA QUANT V4",
            "cycle": horizon,
            "horizon": horizon,
            "direction": side,
            "entry": entry,
            "stop_loss": stop,
            "take_profits": targets,
            "score": item.get("score"),
            "meta_state": "ACTIVE",
            "reason_codes": item.get("reason_codes") or [],
            "warnings": item.get("warnings") or [],
            "created_ms": generated_ms,
            "confidence_label": "سیگنال ACTIVE موتور اصلی ELIA QUANT؛ امتیاز فنی احتمال برد نیست",
            "execution_enabled": False,
        }
        created.append(card)
        symbols.setdefault(symbol, {"signals": []})["signals"].append(card)

    audit = payload.get("audit") if isinstance(payload.get("audit"), dict) else {}
    return {
        "status": str((payload.get("ui_result") or {}).get("status") or ("SIGNALS" if created else "WAIT")),
        "engine_version": str(audit.get("strategy_version") or "ELIA QUANT V4"),
        "generated_at": generated_ms,
        "summary": summary,
        "symbols": symbols,
        "signal_cards": created,
        # The SQLite outbox deduplicates stable signal IDs and only sends while ACTIVE.
        "audit": {"new_signal_events": int(audit.get("new_signal_events") or 0), "created_signals": created},
        "execution_enabled": False,
        "source": payload.get("source") or "ELIA QUANT V4 service-token scan",
    }
