"""Authenticated, bounded publication of research-only cards to ELIA QUANT."""
from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from typing import Callable


class CardSinkError(RuntimeError):
    """Sanitized card-publication failure."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _safe_open(request, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)


def publish_workspace_cards(
    url: str,
    token: str,
    *,
    run_id: int,
    cards: list[dict],
    protection_alerts: list[dict] | None = None,
    active_signals: list[dict] | None = None,
    signal_feed_available: bool = False,
    signal_reviews: list[dict] | None = None,
    status: str = "PARTIAL",
    generated_at_ms: int | None = None,
    timeout: float = 15.0,
    opener: Callable | None = None,
) -> dict:
    parsed = urlsplit(str(url or "").strip())
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path != "/api/quant/research-agent/ingest" or parsed.query or parsed.fragment):
        raise ValueError("Card sink URL must be the exact HTTPS ELIA QUANT ingest route.")
    if not token or not str(token).strip():
        raise ValueError("Workspace Agent ingest token is required.")
    if not isinstance(cards, list) or len(cards) > 24:
        raise ValueError("Workspace Agent card batch is invalid.")
    payload = {
        "contract_version": "elia-workspace-cards.v1",
        "run_id": int(run_id),
        "generated_at_ms": int(generated_at_ms or __import__("time").time() * 1000),
        "status": str(status)[:32],
        "cards": cards,
        "protection_alerts": protection_alerts or [],
        "active_signals": active_signals or [],
        "signal_feed_available": bool(signal_feed_available),
        "signal_reviews": signal_reviews or [],
        "execution_enabled": False,
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > 256_000:
        raise ValueError("Workspace Agent card batch exceeds 256 KB.")
    request = Request(url, data=raw, headers={
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Elia-Research-Ingest": str(token).strip(),
    }, method="POST")
    try:
        with (opener or _safe_open)(request, timeout=timeout) as response:
            status_code = getattr(response, "status", 200)
            result = json.loads(response.read(256_001).decode("utf-8"))
    except HTTPError as exc:
        raise CardSinkError(f"Workspace Agent card API rejected the batch (HTTP {exc.code}).") from None
    except (URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CardSinkError(f"Workspace Agent card publication failed ({type(exc).__name__}).") from None
    if status_code != 200 or not isinstance(result, dict) or result.get("ok") is not True:
        raise CardSinkError("Workspace Agent card API did not confirm persistence.")
    if result.get("execution_enabled") is not False:
        raise CardSinkError("Workspace Agent API did not confirm execution is disabled.")
    return {"status": "published", "stored": int(result.get("stored") or 0), "run_id": int(run_id)}
