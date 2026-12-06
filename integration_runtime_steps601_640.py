"""Stages 601-640: runtime integration facade for provider, quote cache and readiness.

Offline/local orchestration only. No outbound provider calls, credentials, signals or orders.
"""
from __future__ import annotations
from datetime import datetime, timezone
from threading import RLock
from typing import Any, Mapping
import time

from integration_release_gates_steps451_600 import (
    QuoteCache, aggregate_readiness, audit_snapshot, sanitize_diagnostic,
    secret_readiness, validate_quote_cache, MAX_CACHE_AGE_MS,
)

class IntegrationRuntime:
    def __init__(self, *, cache_capacity: int = 128):
        self._lock = RLock()
        self.cache = QuoteCache(cache_capacity)
        self._provider_state: dict[str, Any] = {
            "tiingo": {"state": "STOPPED", "authenticated": False},
            "dxy": {"state": "STOPPED", "authenticated": False},
            "news": {"state": "STOPPED", "authenticated": False},
        }
        self._last_snapshot_audit: dict[str, Any] | None = None
        self._last_ingest: dict[str, Any] | None = None

    def ingest_snapshot(self, snapshot: Any, *, now_ms: int | None = None) -> dict:
        now_ms = int(time.time() * 1000) if now_ms is None else now_ms
        if not isinstance(snapshot, Mapping):
            result = {"accepted": False, "reason": "snapshot_not_object"}
        else:
            quotes = snapshot.get("quotes")
            accepted, rejected = [], {}
            if isinstance(quotes, Mapping):
                for symbol in ("EURUSD", "GBPUSD"):
                    quote = quotes.get(symbol)
                    if quote is None:
                        rejected[symbol] = ["quote_missing"]
                        continue
                    if isinstance(quote, Mapping):
                        candidate = dict(quote)
                        candidate.setdefault("symbol", symbol)
                        # The snapshot quote contract is spot quote; cache is symbol-level.
                        candidate.setdefault("timeframe", "M5")
                        candidate.setdefault("timestamp", candidate.get("ts"))
                        checked = validate_quote_cache(candidate, now_ms=now_ms)
                        if not isinstance(candidate.get("source"), str) or not candidate.get("source", "").strip():
                            checked["usable"] = False
                            checked["errors"].append("source_missing")
                        if not checked["usable"]:
                            rejected[symbol] = checked["errors"]
                            continue
                        stored = self.cache.put(candidate, now_ms=now_ms)
                        if stored.get("accepted"):
                            accepted.append(symbol)
                        else:
                            rejected[symbol] = stored.get("reason", ["cache_rejected"])
                    else:
                        rejected[symbol] = ["quote_not_object"]
            else:
                rejected["quotes"] = ["quotes_not_object"]
            result = {"accepted": bool(accepted), "accepted_symbols": accepted,
                      "rejected": rejected, "execution_enabled": False, "orders_sent": 0}
        with self._lock:
            self._last_ingest = sanitize_diagnostic(result)
            if isinstance(snapshot, Mapping):
                self._last_snapshot_audit = audit_snapshot(
                    snapshot, expected_symbol=snapshot.get("symbol", "EURUSD"), now_ms=now_ms
                ) if "symbol" in snapshot else {"status": "NOT_APPLICABLE", "errors": ["multi_symbol_snapshot"]}
        return result

    def set_provider_state(self, provider: str, *, state: str, authenticated: bool = False) -> bool:
        if provider not in self._provider_state or state not in {"STOPPED", "CONNECTING", "READY", "DEGRADED"}:
            return False
        with self._lock:
            self._provider_state[provider] = {"state": state, "authenticated": authenticated is True}
        return True

    def status(self, *, now_ms: int | None = None, env: Mapping[str, str] | None = None) -> dict:
        now_ms = int(time.time() * 1000) if now_ms is None else now_ms
        with self._lock:
            providers = {k: dict(v) for k, v in self._provider_state.items()}
            ingest = dict(self._last_ingest or {"accepted": False, "reason": "no_snapshot_ingested"})
            audit = dict(self._last_snapshot_audit or {"status": "NOT_RUN", "errors": ["no_snapshot_audited"]})
        secrets = secret_readiness(env)
        checks = [
            {"status": "PASS" if any(p["state"] == "READY" and p["authenticated"] for p in providers.values()) else "WAIT"},
            {"status": "PASS" if secrets["status"] == "READY" else "WAIT"},
            {"status": "PASS" if ingest.get("accepted") else "WAIT"},
            {"status": "PASS" if audit["status"] in {"PASS", "NOT_APPLICABLE"} else "WAIT"},
        ]
        return {
            "status": aggregate_readiness(checks)["status"],
            "providers": providers,
            "secrets": {"status": secrets["status"], "configured_keys": secrets["configured_keys"],
                        "values_exposed": False},
            "last_ingest": sanitize_diagnostic(ingest),
            "snapshot_audit": audit,
            "checks": {"provider_authenticated": checks[0]["status"] == "PASS",
                       "secret_configured": checks[1]["status"] == "PASS",
                       "snapshot_accepted": checks[2]["status"] == "PASS",
                       "snapshot_audit": checks[3]["status"] == "PASS"},
            "execution_enabled": False, "deployment_allowed": False, "orders_sent": 0,
        }
