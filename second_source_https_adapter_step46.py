"""Step 46: authenticated HTTPS polling adapter for a non-Tiingo quote provider.

Provider-specific parsing is intentionally explicit and configurable through
field names. TLS certificate verification remains enabled. No credentials are
stored in this module or included in returned diagnostics.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

_TIINGO = re.compile(r"^tiingo", re.I)


@dataclass(frozen=True)
class QuoteFieldMap:
    symbol: str = "symbol"
    timestamp_ms: str = "timestamp_utc_ms"
    bid: str = "bid"
    ask: str = "ask"


class SecondSourceHttpsAdapter:
    """Fetch one quote over HTTPS and normalize it for Step 44 ingress."""

    def __init__(self, *, endpoint: str, provider_id: str, token_env: str,
                 field_map: QuoteFieldMap | None = None, timeout_seconds: float = 5.0,
                 max_response_bytes: int = 64_000,
                 opener: Callable[..., Any] = urlopen,
                 clock_ms: Callable[[], int] | None = None):
        parsed = urlparse(endpoint) if isinstance(endpoint, str) else None
        if not parsed or parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("endpoint must be an absolute HTTPS URL")
        if not isinstance(provider_id, str) or not provider_id.strip() or _TIINGO.match(provider_id.strip()):
            raise ValueError("provider_id must identify a non-Tiingo source")
        if not isinstance(token_env, str) or not re.fullmatch(r"[A-Z_][A-Z0-9_]*", token_env):
            raise ValueError("token_env must be an environment variable name")
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or not 0.1 <= timeout_seconds <= 30:
            raise ValueError("timeout_seconds must be between 0.1 and 30")
        if isinstance(max_response_bytes, bool) or not isinstance(max_response_bytes, int) or not 128 <= max_response_bytes <= 1_000_000:
            raise ValueError("max_response_bytes must be between 128 and 1000000")
        self.endpoint, self.provider_id, self.token_env = endpoint, provider_id.strip(), token_env
        self.field_map = field_map or QuoteFieldMap()
        self.timeout_seconds, self.max_response_bytes = float(timeout_seconds), max_response_bytes
        self._opener = opener
        self._clock_ms = clock_ms or (lambda: int(time.time() * 1000))

    def fetch(self, *, expected_symbol: str) -> dict[str, Any]:
        symbol = expected_symbol.strip().upper() if isinstance(expected_symbol, str) else ""
        if symbol not in {"EURUSD", "GBPUSD"}:
            raise ValueError("expected_symbol must be EURUSD or GBPUSD")
        token = os.environ.get(self.token_env)
        if not token:
            return {"accepted": False, "reason": "CREDENTIAL_MISSING", "source": self.provider_id}
        request = Request(self.endpoint, headers={"Authorization": f"Bearer {token}",
                                                   "Accept": "application/json",
                                                   "User-Agent": "ForexResearchQuoteAdapter/1.0"})
        try:
            # urllib's default HTTPS context validates certificate chain and hostname.
            with self._opener(request, timeout=self.timeout_seconds) as response:
                status = getattr(response, "status", 200)
                if status != 200:
                    return {"accepted": False, "reason": "HTTP_STATUS_NOT_OK", "source": self.provider_id}
                raw = response.read(self.max_response_bytes + 1)
            if len(raw) > self.max_response_bytes:
                return {"accepted": False, "reason": "RESPONSE_TOO_LARGE", "source": self.provider_id}
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("provider response must be a JSON object")
            fm = self.field_map
            actual_symbol = payload.get(fm.symbol)
            if not isinstance(actual_symbol, str) or actual_symbol.strip().upper() != symbol:
                raise ValueError("provider symbol mismatch")
            source_ts = payload.get(fm.timestamp_ms)
            bid, ask = payload.get(fm.bid), payload.get(fm.ask)
            if isinstance(source_ts, bool) or not isinstance(source_ts, int) or source_ts < 0:
                raise ValueError("provider timestamp must be UTC milliseconds")
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (bid, ask)):
                raise ValueError("provider bid/ask must be numeric")
            received = self._clock_ms()
            if isinstance(received, bool) or not isinstance(received, int) or received < 0:
                raise ValueError("local receipt clock is invalid")
            if source_ts > received + 1_000:
                raise ValueError("provider timestamp is ahead of local clock")
            if bid <= 0 or ask <= 0 or bid > ask:
                raise ValueError("provider bid/ask are invalid")
            return {"accepted": True, "observation": {
                "symbol": symbol, "source": self.provider_id,
                "source_timestamp_utc_ms": source_ts, "received_at_utc_ms": received,
                "connected": True, "bid": float(bid), "ask": float(ask)},
                "provider_identity_verified": False, "independence_verified": False}
        except (HTTPError, URLError, TimeoutError, OSError):
            return {"accepted": False, "reason": "NETWORK_OR_HTTP_ERROR", "source": self.provider_id}
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError):
            return {"accepted": False, "reason": "INVALID_PROVIDER_PAYLOAD", "source": self.provider_id}
