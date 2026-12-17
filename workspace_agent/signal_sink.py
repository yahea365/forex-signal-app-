"""Read-only, authenticated relay for durable ELIA QUANT signal events."""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from typing import Callable
import time


class SignalSinkError(RuntimeError):
    """Sanitized failure while reading ELIA QUANT core signal events."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _safe_open(request, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)


def _created_ms(value) -> int | None:
    try:
        if isinstance(value, (int, float)):
            return int(value)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return int(parsed.astimezone(timezone.utc).timestamp() * 1000)
    except (TypeError, ValueError, OverflowError):
        return None


def fetch_elia_quant_signals(
    url: str,
    token: str,
    *,
    timeout: float = 25.0,
    opener: Callable | None = None,
    now_ms: int | None = None,
    max_age_ms: int = 300_000,
) -> dict:
    """Read recent durable signal events; this GET never triggers a scan."""
    parsed = urlsplit(str(url or "").strip())
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path != "/api/quant/research-agent/signals" or parsed.query or parsed.fragment):
        raise ValueError("Signal reader URL must be the exact HTTPS ELIA QUANT read-only signal-events route.")
    if not token or not str(token).strip():
        raise ValueError("ELIA QUANT research-agent service token is required.")
    request = Request(url, headers={
        "Accept": "application/json",
        "X-Elia-Research-Agent": str(token).strip(),
    }, method="GET")
    try:
        with (opener or _safe_open)(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise SignalSinkError("ELIA QUANT signal response exceeded the size limit.")
            if status != 200:
                raise SignalSinkError(f"ELIA QUANT signal endpoint returned HTTP {status}.")
            payload = json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        raise SignalSinkError(f"ELIA QUANT signal endpoint rejected the request (HTTP {exc.code}).") from None
    except (URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SignalSinkError(f"ELIA QUANT signal request failed ({type(exc).__name__}).") from None

    if not isinstance(payload, dict) or payload.get("contract_version") != "elia-workspace-signals.v1":
        raise SignalSinkError("ELIA QUANT durable signal-event contract is incomplete.")
    if payload.get("execution_enabled") is not False:
        raise SignalSinkError("ELIA QUANT did not explicitly confirm that execution is disabled.")
    lifecycle = payload.get("signal_lifecycle")
    if not isinstance(lifecycle, dict) or not isinstance(lifecycle.get("created"), list):
        raise SignalSinkError("ELIA QUANT durable signal lifecycle is missing.")

    now = int(time.time() * 1000) if now_ms is None else int(now_ms)
    max_age = max(60_000, min(int(max_age_ms), 900_000))
    symbols: dict[str, dict] = {}
    created = []
    for item in lifecycle["created"]:
        if not isinstance(item, dict):
            continue
        signal_id = str(item.get("id") or "").strip()
        symbol = str(item.get("symbol") or "").upper()
        side = str(item.get("direction") or "").upper()
        if not signal_id or symbol not in {"EURUSD", "GBPUSD", "USDJPY"} or side not in {"BUY", "SELL"}:
            continue
        created_ms = _created_ms(item.get("created_ms") or item.get("recorded_at"))
        if created_ms is None or now - created_ms < -60_000 or now - created_ms > max_age:
            continue
        try:
            entry = float(item.get("entry"))
            stop = float(item.get("stop_loss"))
            targets = [float(value) for value in (item.get("take_profits") or [])]
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(entry) or not math.isfinite(stop) or not targets or any(not math.isfinite(v) for v in targets):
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
            "engine": str(item.get("engine") or item.get("mode") or "ELIA QUANT"),
            "cycle": str(item.get("cycle") or item.get("mode") or "SCALP"),
            "horizon": str(item.get("horizon") or item.get("mode") or "SCALP"),
            "direction": side,
            "entry": entry,
            "stop_loss": stop,
            "take_profits": targets,
            "score": item.get("score"),
            "meta_state": str(item.get("meta_state") or "ACTIVE").upper(),
            "created_ms": created_ms,
            "confidence_label": "رویداد تازه سیگنال موتور اصلی ELIA QUANT؛ امتیاز فنی احتمال برد نیست",
            "execution_enabled": False,
        }
        if card["meta_state"] != "ACTIVE":
            continue
        created.append(card)
        symbols.setdefault(symbol, {"signals": []})["signals"].append(card)

    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    return {
        "status": str(payload.get("state") or ("SIGNALS" if created else "NO_NEW_EVENTS")),
        "engine_version": "ELIA QUANT durable signal audit",
        "generated_at": int(time.time() * 1000),
        "summary": summary,
        "symbols": symbols,
        "signal_cards": created,
        "audit": {"new_signal_events": len(created), "created_signals": created},
        "execution_enabled": False,
        "source": payload.get("source") or "ELIA_QUANT_DURABLE_SIGNAL_AUDIT",
    }
