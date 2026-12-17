"""Narrow POST-only trigger for the existing ELIA QUANT signal engines."""
from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from typing import Callable


class SignalSinkError(RuntimeError):
    """Sanitized failure while requesting an ELIA QUANT scan."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _safe_open(request, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)


def trigger_elia_quant_scan(
    url: str,
    token: str,
    *,
    timeout: float = 20.0,
    opener: Callable | None = None,
) -> dict:
    """Ask the existing ELIA QUANT core to run and persist its current scan.

    This client can POST only to /api/research-agent/scan. It never submits
    snapshots, modifies engine settings, touches accounts, or places orders.
    """
    parsed = urlsplit(str(url or "").strip())
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path != "/api/research-agent/scan" or parsed.query or parsed.fragment):
        raise ValueError("Signal sink URL must be the exact HTTPS research-agent scan route.")
    if not token or not str(token).strip():
        raise ValueError("Signal sink token is required.")

    request = Request(
        url,
        data=b"{}",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Elia-Research-Agent": str(token).strip(),
        },
        method="POST",
    )
    opener = opener or _safe_open
    try:
        with opener(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise SignalSinkError("ELIA QUANT scan response exceeded the size limit.")
            if status != 200:
                raise SignalSinkError(f"ELIA QUANT scan returned HTTP {status}.")
            result = json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        raise SignalSinkError(f"ELIA QUANT scan rejected the request (HTTP {exc.code}).") from None
    except (URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SignalSinkError(f"ELIA QUANT scan request failed ({type(exc).__name__}).") from None

    if not isinstance(result, dict) or not isinstance(result.get("symbols"), dict):
        raise SignalSinkError("ELIA QUANT returned an unexpected scan contract.")
    if result.get("execution_enabled") is not False:
        raise SignalSinkError("ELIA QUANT response did not confirm execution is disabled.")
    if not isinstance(result.get("summary"), dict):
        raise SignalSinkError("ELIA QUANT scan summary is missing.")
    audit = result.get("audit") if isinstance(result.get("audit"), dict) else {}
    return {
        "status": str(result.get("status") or "UNKNOWN"),
        "engine_version": str(result.get("engine_version") or "UNKNOWN"),
        "generated_at": result.get("generated_at"),
        "summary": result["summary"],
        "symbols": result["symbols"],
        "signal_cards": result.get("signal_cards") if isinstance(result.get("signal_cards"), list) else [],
        "audit": {
            "scan_saved": audit.get("scan_saved", 0),
            "new_signal_events": audit.get("new_signal_events", 0),
            "strategy_version": audit.get("strategy_version"),
        },
        "execution_enabled": False,
    }
