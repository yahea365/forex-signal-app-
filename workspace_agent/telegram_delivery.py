"""Guarded Telegram delivery for research reports; never handles trading orders."""
from __future__ import annotations

import json
import os
from typing import Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode


class TelegramDeliveryError(RuntimeError):
    """Sanitized Telegram delivery failure; never includes credentials."""

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def _safe_open(request, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)

def _split_messages(message: str, max_chars: int = 3900) -> list[str]:
    """Split long research reports at line boundaries under Telegram's message limit."""
    chunks: list[str] = []
    current = ""
    for line in message.splitlines(keepends=True):
        while len(line) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:max_chars])
            line = line[max_chars:]
        if len(current) + len(line) > max_chars:
            if current:
                chunks.append(current)
            current = line
        else:
            current += line
    if current:
        chunks.append(current)
    return chunks or [message[:max_chars]]



def verify_telegram_destination(
    *, environ: Mapping[str, str] | None = None, opener: Callable | None = None,
) -> dict[str, str]:
    """Verify bot credentials and destination chat without sending a message."""
    env = os.environ if environ is None else environ
    if env.get("TELEGRAM_ENABLED", "").strip().lower() != "true":
        return {"status": "disabled"}
    token = env.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = env.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise TelegramDeliveryError("Telegram destination check requires bot token and chat ID.")
    request = Request(
        f"https://api.telegram.org/bot{token}/getChat?{urlencode({'chat_id': chat_id})}",
        headers={"Accept": "application/json"}, method="GET",
    )
    try:
        with (opener or _safe_open)(request, timeout=10) as response:
            body = json.loads(response.read(4096).decode("utf-8"))
        if not isinstance(body, dict) or body.get("ok") is not True:
            description = str((body or {}).get("description") or "destination rejected")[:140]
            raise TelegramDeliveryError(f"Telegram destination check failed: {description}")
        result = body.get("result")
        if not isinstance(result, dict) or str(result.get("id")) != chat_id:
            raise TelegramDeliveryError("Telegram returned a different destination chat ID.")
    except HTTPError as exc:
        try:
            body = json.loads(exc.read(4096).decode("utf-8"))
            description = str(body.get("description") or "request rejected")[:140]
        except Exception:
            description = "request rejected"
        raise TelegramDeliveryError(f"Telegram destination check failed (HTTP {exc.code}): {description}") from None
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        if isinstance(exc, TelegramDeliveryError):
            raise
        raise TelegramDeliveryError(f"Telegram destination check failed ({type(exc).__name__}).") from None
    return {"status": "verified"}

def send_research_report(
    message: str,
    *,
    environ: Mapping[str, str] | None = None,
    opener: Callable | None = None,
) -> dict[str, str]:
    """Send a research-only report when explicitly enabled.

    Delivery is disabled by default. Credentials are read only from the process
    environment and are never returned, logged, or embedded in exceptions.
    """
    env = os.environ if environ is None else environ
    opener = opener or _safe_open
    if env.get("TELEGRAM_ENABLED", "").strip().lower() != "true":
        return {"status": "disabled"}

    token = env.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = env.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise TelegramDeliveryError("Telegram delivery is enabled but credentials are missing.")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("Research report message must be a non-empty string.")
    messages = _split_messages(message)
    try:
        for part in messages:
            payload_data = {"chat_id": chat_id, "text": part}
            if any(tag in part for tag in ("<b>", "</b>", "<code>", "</code>", "<i>", "</i>")):
                payload_data["parse_mode"] = "HTML"
            payload = json.dumps(payload_data).encode("utf-8")
            request = Request(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener(request, timeout=10) as response:
                result = json.loads(response.read().decode("utf-8"))
            if not isinstance(result, dict) or result.get("ok") is not True:
                raise TelegramDeliveryError("Telegram rejected the research report.")
    except HTTPError as exc:
        # Telegram's JSON description is useful for fixing chat/token issues;
        # never surface the request URL, which contains the bot token.
        try:
            body = json.loads(exc.read(4096).decode("utf-8"))
            description = str(body.get("description") or "request rejected")[:140]
        except Exception:
            description = "request rejected"
        raise TelegramDeliveryError(f"Telegram API rejected report (HTTP {exc.code}): {description}") from None
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        raise TelegramDeliveryError(f"Telegram delivery request failed ({type(exc).__name__}).") from None

    return {"status": "sent"}
