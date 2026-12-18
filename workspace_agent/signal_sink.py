"""Authenticated, bounded read-only bridge to ELIA QUANT's current signal analysis."""
from __future__ import annotations

import hashlib
import json
import math
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from typing import Callable


ADVISORY_REVIEW_REASON_PREFIXES = (
    "LOW_LIQUIDITY_SESSION",
    "STRONG_MTF_OPPOSITION",
    "UNRESOLVED_HIGH_IMPACT_RELEASE",
    "HIGH_IMPACT_NEWS_UPCOMING_REVIEW",
    "SPREAD_CONSUMES_RISK_BUDGET",
    "VOLATILITY_DEAD_SCALP_REVIEW",
    "VOLATILITY_EXTREME_MANUAL_REVIEW",
    "HIDDEN_SELF_HEDGE_WITHIN_SPREAD_REVIEW",
    "D1_STRONGLY_OPPOSED",
    "DXY_CONTEXT_CONFLICT",
    "ANTI_CHASING_ENTRY",
    "REGIME_ENGINE_MISMATCH_COUNTERFACTUAL_ONLY",
    "USDJPY_DIRECTIONAL_LEVELS_REPAIRED",
    "REGIME_EXTREME",
)


def _advisory_only_review(reason_codes) -> bool:
    reasons = [str(x) for x in (reason_codes or []) if str(x).strip()]
    return bool(reasons) and all(
        any(code == prefix or code.startswith(prefix + "_")
            for prefix in ADVISORY_REVIEW_REASON_PREFIXES)
        for code in reasons
    )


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
    max_age_ms: int = 300_000,
) -> dict:
    """Read the current automatic ELIA QUANT analysis; never trigger scans or orders.

    Demo mode retains ACTIVE, WATCHLIST, RESEARCH_ONLY, ACCEPTED and advisory-only
    REVIEW candidates. ACCEPTED/advisory REVIEW map to READY_FOR_TEAM_REVIEW, not
    ACTIVE, and require complete valid geometry. REJECTED/BLOCKED, incomplete
    non-advisory review, missing-meta and stale cards remain excluded.
    """
    parsed = urlsplit(str(url or "").strip())
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path != "/api/quant/research-agent/signals" or parsed.query or parsed.fragment):
        raise ValueError("Signal sink URL must be the exact HTTPS ELIA QUANT research-agent signals route.")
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
                raise SignalSinkError(f"ELIA QUANT signals returned HTTP {status}.")
            payload = json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        raise SignalSinkError(f"ELIA QUANT signals rejected the request (HTTP {exc.code}).") from None
    except (URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SignalSinkError(f"ELIA QUANT signals request failed ({type(exc).__name__}).") from None

    if not isinstance(payload, dict) or not isinstance(payload.get("summary"), dict):
        raise SignalSinkError("ELIA QUANT automatic-signal response contract is incomplete.")
    if payload.get("execution_enabled") is not False:
        raise SignalSinkError("ELIA QUANT did not explicitly confirm that execution is disabled.")
    raw_symbols = payload.get("symbols")
    if not isinstance(raw_symbols, dict):
        raise SignalSinkError("ELIA QUANT automatic-signal symbol map is missing.")

    now = int(time.time() * 1000) if now_ms is None else int(now_ms)
    max_age = max(60_000, min(int(max_age_ms), 900_000))
    generated = payload.get("updated_at_ms")
    try:
        generated_ms = int(generated)
    except (TypeError, ValueError, OverflowError):
        generated_ms = 0
    if generated_ms <= 0 or generated_ms > now + 60_000 or now - generated_ms > max_age:
        raise SignalSinkError("ELIA QUANT signal result is stale or has an invalid timestamp.")

    created = []
    symbols: dict[str, dict] = {}
    for symbol_key, analysis in raw_symbols.items():
        symbol = str(symbol_key).upper()
        if symbol not in {"EURUSD", "GBPUSD", "USDJPY"} or not isinstance(analysis, dict):
            continue
        signals = analysis.get("signals")
        if not isinstance(signals, list):
            continue
        for item in signals:
            if not isinstance(item, dict) or item.get("execution_enabled") is not False:
                continue
            embedded = item.get("meta_decision") if isinstance(item.get("meta_decision"), dict) else {}
            meta_state = str(embedded.get("state") or item.get("meta_state") or "").upper()
            reason_codes = embedded.get("reason_codes") or item.get("reason_codes") or []
            # ACCEPTED and advisory-only REVIEW candidates passed the hard data
            # and geometry gates. Surface them as VALID for a human, never ACTIVE.
            if meta_state == "ACCEPTED" or (
                meta_state == "REVIEW" and _advisory_only_review(reason_codes)
            ):
                meta_state = "READY_FOR_TEAM_REVIEW"
            if meta_state not in {"ACTIVE", "WATCHLIST", "RESEARCH_ONLY", "OBSERVE_ONLY", "READY_FOR_TEAM_REVIEW"}:
                continue
            tier_map = {
                "ACTIVE": ("STRONG", 1),
                "READY_FOR_TEAM_REVIEW": ("VALID", 2),
                "WATCHLIST": ("VALID", 2),
                "RESEARCH_ONLY": ("FORMING", 3),
                "OBSERVE_ONLY": ("FORMING", 3),
            }
            tier, tier_index = tier_map[meta_state]
            side = str(item.get("direction") or "").upper()
            horizon = str(item.get("horizon") or item.get("cycle") or item.get("engine") or "SCALP").upper()
            if horizon not in {"SCALP", "SWING", "MULTI_DAY", "REVERSAL"}:
                horizon = "SCALP"
            if side not in {"BUY", "SELL"}:
                continue
            entry = stop = None
            targets: list[float] = []
            raw_targets = item.get("take_profits") if isinstance(item.get("take_profits"), list) else []
            levels_complete = item.get("entry") is not None and item.get("stop_loss") is not None and bool(raw_targets)
            if levels_complete:
                try:
                    entry = float(item.get("entry"))
                    stop = float(item.get("stop_loss"))
                    targets = [float(value) for value in raw_targets]
                except (TypeError, ValueError, OverflowError):
                    levels_complete = False
                if levels_complete:
                    levels_complete = (
                        math.isfinite(entry) and math.isfinite(stop) and 1 <= len(targets) <= 3
                        and all(math.isfinite(value) for value in targets)
                    )
                if levels_complete:
                    bounds = {"EURUSD": (0.5, 2.0), "GBPUSD": (0.5, 3.0), "USDJPY": (50.0, 300.0)}[symbol]
                    levels_complete = not any(
                        value < bounds[0] or value > bounds[1] for value in [entry, stop, *targets]
                    )
                if levels_complete:
                    levels_complete = (
                        stop < entry and all(value > entry for value in targets)
                        if side == "BUY" else stop > entry and all(value < entry for value in targets)
                    )
            if meta_state in {"ACTIVE", "READY_FOR_TEAM_REVIEW"} and not levels_complete:
                continue
            if not levels_complete:
                # WATCHLIST / RESEARCH_ONLY candidates remain visible without invented levels.
                entry = stop = None
                targets = []
            identity = {
                "symbol": symbol, "horizon": horizon, "direction": side,
                "source_bar": item.get("signal_candle_ts") or item.get("trigger_candle_ts"),
                "meta_state": meta_state,
                "entry": entry, "stop_loss": stop, "take_profits": targets,
            }
            signal_id = str(item.get("signal_id") or ("v4:" + hashlib.sha256(
                json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()))
            raw_created = (item.get("signal_created_at_ms") or item.get("created_at_ms")
                           or item.get("signal_candle_ts") or item.get("trigger_candle_ts"))
            try:
                signal_created_ms = int(raw_created) if raw_created is not None else None
                if signal_created_ms is not None and signal_created_ms < 10**12:
                    signal_created_ms *= 1000
            except (TypeError, ValueError, OverflowError):
                signal_created_ms = None
            card = {
                "signal_id": signal_id, "symbol": symbol, "engine": "ELIA QUANT V4",
                "signal_created_ms": signal_created_ms,
                "cycle": horizon, "horizon": horizon, "direction": side,
                "entry": entry, "stop_loss": stop, "take_profits": targets,
                "score": item.get("score"), "meta_state": meta_state,
                "tier": tier, "tier_index": tier_index,
                "reason_codes": embedded.get("reason_codes") or item.get("reason_codes") or [],
                "warnings": item.get("warnings") or [],
                "created_ms": generated_ms,
                "confidence_label": f"رده {tier_index} ({tier}) از تحلیل ELIA QUANT؛ امتیاز فنی احتمال برد نیست",
                "execution_enabled": False,
            }
            created.append(card)
            symbols.setdefault(symbol, {"signals": []})["signals"].append(card)

    return {
        "status": str(payload.get("state") or ("SIGNALS" if created else "WAIT")),
        "engine_version": "ELIA QUANT automatic analysis",
        "generated_at": generated_ms,
        "summary": payload["summary"],
        "symbols": symbols,
        "signal_cards": created,
        "audit": {"new_signal_events": len(created), "created_signals": created},
        "execution_enabled": False,
        "source": payload.get("source") or "ELIA QUANT automatic eight-core analysis",
    }
