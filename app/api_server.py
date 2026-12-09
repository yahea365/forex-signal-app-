#!/usr/bin/env python3
"""Local API for the user-controlled FX analysis app. No order execution."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock, Lock, Thread, Event
from typing import Any
import copy
import json
import os
import sys
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
from signal_service_v1 import scan as run_scan  # noqa: E402
from elia_v3_adapter import run_v3, _news_effect_overlay  # noqa: E402
from news_signal_context_v1 import build_news_signal_context  # noqa: E402
from probabilistic_forecast_v1 import forecast_snapshot  # noqa: E402
from elia_predictive_ai_v1 import predictive_ai_snapshot  # noqa: E402
from dukascopy_history_provider import fetch_dukascopy_m15, fetch_yahoo_m15, _continuous_m15_tail  # noqa: E402
from forecast_data_store import save_forecast_candles, load_forecast_candles  # noqa: E402
from forecast_recommendations import statistical_recommendation, ai_recommendation  # noqa: E402
from forecast_calibration import merge_persisted_market_history, record_and_resolve  # noqa: E402
from signal_engine_v2 import swing_risk_monitor  # noqa: E402
from signal_engine_v1 import validate_bars, DataError  # noqa: E402
from audit_store import record_scan, get_signal_history, get_scan_history, get_daily_signal_audit, review_signal_outcomes  # noqa: E402
from tiingo_fx_stream import TiingoFxStream  # noqa: E402
from tiingo_fx_adapter import TiingoError  # noqa: E402
from tiingo_candle_manager import TiingoCandleManager  # noqa: E402
from market_context_gate_v1 import validate_dxy_context, evaluate_news_context  # noqa: E402
from finance_calendar_client import FinanceCalendarClient  # noqa: E402
from realmarketapi_dxy_client import RealMarketDxyClient  # noqa: E402
from biquote_dxy_client import BiQuoteDxyClient  # noqa: E402
from xoomar_calendar_client import XoomarCalendarClient  # noqa: E402
from biquote_calendar_client import BiQuoteCalendarClient  # noqa: E402
from biquote_fx_feed import BiQuoteFxFeed  # noqa: E402
from market_context_v1 import market_structure  # noqa: E402
from product_contract import get_app_contract  # noqa: E402
from deployment_readiness import deployment_preflight  # noqa: E402
from release_readiness import build_release_readiness, pwa_assets_exist  # noqa: E402
from operational_storage import storage_status  # noqa: E402
from auth_security import authenticate_password, issue_token, verify_token, revoke_token, auth_configured  # noqa: E402
from account_store import create_user, change_password, change_username, admin_reset_password, list_users, set_user_enabled, delete_user, revoke_user_sessions  # noqa: E402
from integration_runtime_steps601_640 import IntegrationRuntime  # noqa: E402
from candle_scan_gate_steps681_720 import evaluate_scan_candle_gate  # noqa: E402
from candle_integrity_bridge_steps641_680 import audit_snapshot_candles  # noqa: E402
from provider_control_plane_steps1111_1260 import ProviderControlPlane  # noqa: E402
from request_throttle import SlidingWindowLimiter  # noqa: E402
from durable_request_throttle import SQLiteSlidingWindowLimiter  # noqa: E402

app = FastAPI(title="FX Market Analyst API", version="0.1.0", docs_url="/api/docs")
_integration_runtime = IntegrationRuntime()
_provider_control_plane = ProviderControlPlane(env=__import__("os").environ)

# Snapshot ingestion is a local development boundary, not a general file upload.
# Keep requests bounded until an authenticated provider/file-ingestion design exists.
MAX_MARKET_SNAPSHOT_BYTES = 2 * 1024 * 1024

# Local mode is loopback-only. Production mode permits remote access only after
# explicit host/origin/TLS/auth configuration and bearer-token validation.
_LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1", "testserver", "testclient"}
_PUBLIC_API_PATHS = {"/api/app-contract", "/api/deployment/preflight", "/api/auth/login", "/api/auth/register", "/api/forecast/data-status"}
_login_attempts: dict[str, list[float]] = {}
_login_attempts_lock = RLock()
_throttle_db = __import__("os").environ.get("FX_THROTTLE_DB_PATH", "").strip()
_action_limiter = (SQLiteSlidingWindowLimiter(_throttle_db) if _throttle_db else SlidingWindowLimiter(max_keys=4096))
_ACTION_LIMITS = {"/api/scan/now": (30, 60), "/api/scan/start": (6, 60), "/api/market-snapshot": (60, 60)}

def _api_reject(status: int, detail: str, headers: dict[str, str] | None = None):
    response = JSONResponse(status_code=status, content={"detail": detail}, headers=headers or {})
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response

def _production_host_origin_allowlist(env: dict[str, str] | None = None) -> tuple[set[str], set[str]]:
    """Build exact production host/origin allowlists for Render, Railway and custom domains.

    Railway exposes RAILWAY_PUBLIC_DOMAIN as a bare public hostname. RAILWAY_STATIC_URL
    may be a URL; normalize both to one exact HTTPS origin. Explicit FX allowlists
    remain available for multiple Railway services/custom domains.
    """
    from urllib.parse import urlsplit
    source_env = __import__("os").environ if env is None else env
    hosts = {x.strip().lower().rstrip(".") for x in source_env.get("FX_ALLOWED_HOSTS", "").split(",") if x.strip()}
    origins = {x.strip().rstrip("/") for x in source_env.get("FX_ALLOWED_ORIGINS", "").split(",") if x.strip()}
    candidates = [
        source_env.get("RENDER_EXTERNAL_HOSTNAME", ""),
        source_env.get("RAILWAY_PUBLIC_DOMAIN", ""),
        source_env.get("RAILWAY_STATIC_URL", ""),
    ]
    for raw in candidates:
        value = raw.strip()
        if not value:
            continue
        try:
            parsed = urlsplit(value if "://" in value else "//" + value)
            host = (parsed.hostname or "").encode("idna").decode("ascii").lower().rstrip(".")
            if not host or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
                continue
            port = f":{parsed.port}" if parsed.port else ""
            hosts.add(host)
            origins.add(f"https://{host}{port}")
        except (ValueError, UnicodeError):
            continue
    return hosts, origins


def _csp_connect_sources(env: dict[str, str] | None = None) -> str:
    """Return a safely validated CSP connect-src suffix for explicitly allowed HTTPS origins.

    FX_ALLOWED_ORIGINS is shared with the production API/CORS allowlist. Invalid entries
    are ignored here and independently cause deployment preflight to remain blocked.
    """
    from urllib.parse import urlsplit
    source_env = __import__("os").environ if env is None else env
    approved: set[str] = set()
    for raw in source_env.get("FX_ALLOWED_ORIGINS", "").split(","):
        candidate = raw.strip().rstrip("/")
        if not candidate:
            continue
        try:
            parsed = urlsplit(candidate)
            # CSP source expressions are emitted only for a bare HTTPS origin.
            if (parsed.scheme.lower() == "https" and parsed.hostname and
                    parsed.username is None and parsed.password is None and
                    parsed.path in ("", "/") and not parsed.query and not parsed.fragment):
                host = parsed.hostname.encode("idna").decode("ascii").lower()
                port = f":{parsed.port}" if parsed.port else ""
                approved.add(f"https://{host}{port}")
        except (ValueError, UnicodeError):
            continue
    return " ".join(sorted(approved))

@app.middleware("http")
async def secure_api_boundary(request: Request, call_next):
    path = request.url.path
    is_api = path.startswith("/api/")
    mode = __import__("os").environ.get("FX_DEPLOYMENT_MODE", "local").strip().lower() or "local"
    if is_api and path in {"/api/auth/login", "/api/auth/register", "/api/auth/change-password"} and request.method == "POST":
        raw_login_length = request.headers.get("content-length")
        if raw_login_length and raw_login_length.isdigit() and int(raw_login_length) > 8192:
            return _api_reject(413, "درخواست احراز هویت بیش از اندازه بزرگ است.")
    if is_api and path == "/api/market-snapshot" and request.method == "POST":
        raw_length = request.headers.get("content-length")
        if raw_length is None:
            return _api_reject(411, "برای دریافت snapshot باید Content-Length مشخص باشد.")
        try:
            content_length = int(raw_length)
        except (TypeError, ValueError):
            return _api_reject(400, "Content-Length نامعتبر است.")
        if content_length < 0:
            return _api_reject(400, "Content-Length نامعتبر است.")
        if content_length > MAX_MARKET_SNAPSHOT_BYTES:
            return _api_reject(413, "حجم snapshot از سقف مجاز ۲ مگابایت بیشتر است.")

    if is_api and path in _ACTION_LIMITS and request.method == "POST":
        # Uvicorn trusts forwarded headers only from the local Caddy proxy in the
        # cloud compose deployment; request.client.host is therefore the resolved
        # peer address without parsing caller-controlled X-Forwarded-For ourselves.
        peer = request.client.host if request.client else "unknown"
        limit, window = _ACTION_LIMITS[path]
        admitted, retry_after = _action_limiter.check((peer, path), limit=limit, window_seconds=window)
        if not admitted:
            return _api_reject(429, "تعداد درخواست‌های این عملیات زیاد است؛ کمی بعد دوباره تلاش کنید.",
                               {"Retry-After": str(retry_after)})

    if is_api:
        import ipaddress, os
        client_host = request.client.host if request.client else ""
        try:
            loopback = ipaddress.ip_address(client_host).is_loopback
        except ValueError:
            loopback = client_host == "testclient"
        hostname = (request.url.hostname or "").lower().strip("[]")
        origin = request.headers.get("origin", "").rstrip("/")

        if mode == "local":
            if not loopback:
                return _api_reject(403, "این API فقط از همان دستگاه (localhost) قابل دسترسی است.")
            if hostname not in _LOCAL_HOSTNAMES:
                return _api_reject(400, "نام میزبان مجاز نیست؛ از localhost یا 127.0.0.1 استفاده کنید.")
        elif mode == "production":
            # Accept only exact platform-assigned domains or operator allowlists.
            # Railway and Render are both supported; no wildcard host matching.
            allowed_hosts, allowed_origins = _production_host_origin_allowlist()
            if not allowed_hosts or hostname not in allowed_hosts:
                return _api_reject(400, "میزبان درخواست در فهرست مجاز نیست.")
            if origin and origin not in allowed_origins:
                return _api_reject(403, "مبدأ درخواست مجاز نیست.")
            forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
            tls_ok = request.url.scheme == "https" or (os.environ.get("FX_TRUST_PROXY_TLS", "").lower() == "true" and forwarded_proto == "https")
            if not tls_ok:
                return _api_reject(400, "اتصال امن HTTPS الزامی است.")
            if request.method == "OPTIONS":
                response = JSONResponse(status_code=204, content=None)
                response.headers["Cache-Control"] = "no-store, max-age=0"
                response.headers["Pragma"] = "no-cache"
                if origin:
                    response.headers["Access-Control-Allow-Origin"] = origin
                    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
                    response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
                    response.headers["Access-Control-Max-Age"] = "600"
                    response.headers["Vary"] = "Origin"
                return response
            if path not in _PUBLIC_API_PATHS:
                auth_header = request.headers.get("authorization", "")
                scheme, _, token = auth_header.partition(" ")
                claims = verify_token(token) if scheme.lower() == "bearer" and token else None
                if not claims:
                    return _api_reject(401, "ورود معتبر لازم است یا نشست منقضی شده است.", {"WWW-Authenticate": "Bearer"})
                request.state.auth_user = claims.get("sub")
                request.state.auth_role = claims.get("role", "user")
        else:
            return _api_reject(503, "حالت استقرار نامعتبر است؛ API مسدود شد.")

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    connect_sources = _csp_connect_sources()
    connect_src = "'self'" + (f" {connect_sources}" if connect_sources else "")
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        f"connect-src {connect_src}; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
    )
    if is_api:
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        _, _cors_origins = _production_host_origin_allowlist()
        if mode == "production" and origin and origin in _cors_origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
    return response
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
_lock = RLock()
SCAN_INTERVAL_SECONDS = 60
_worker_guard = RLock()
_worker_stop = Event()
_worker_thread: Thread | None = None
_guardian_stop = Event()
_guardian_thread: Thread | None = None
_lifecycle_review_lock = Lock()
_tiingo_stream: TiingoFxStream | None = None
_tiingo_candles: TiingoCandleManager | None = None
_biquote_fx_feed: BiQuoteFxFeed | None = None
_tiingo_guard = RLock()
_finance_calendar_guard = RLock()
_finance_calendar_client: FinanceCalendarClient | None = None
_news_refresh_thread: Thread | None = None
_last_news_refresh_started_ms = 0
NEWS_REVALIDATION_INTERVAL_MS = 4 * 60_000
_dxy_guard = RLock()
_dxy_client: RealMarketDxyClient | None = None
_biquote_dxy_client: BiQuoteDxyClient | None = None
_xoomar_calendar_client: XoomarCalendarClient | None = None
_biquote_calendar_client: BiQuoteCalendarClient | None = None
_market_context_cache: dict[str, Any] = {"dxy": None, "news": None, "fetched_at": 0}
_market_context_lock = RLock()
_dxy_refresh_thread: Thread | None = None
_last_dxy_refresh_started_ms = 0
DXY_REVALIDATION_INTERVAL_MS = 5 * 60_000
_dukascopy_thread: Thread | None = None
_dukascopy_stop = Event()
_shadow_scan_guard = RLock()
_shadow_scan_stop = Event()
_shadow_scan_thread: Thread | None = None
_dukascopy_guard = RLock()
_dukascopy_status: dict[str, Any] = {"status": "NOT_STARTED", "source": None, "last_error": None, "updated_at": None, "bars": {}}
DUKASCOPY_REFRESH_SECONDS = 900

_state: dict[str, Any] = {
    "active": False,
    "snapshot": None,
    "last_scan": None,
    "history": [],
    "updated_at": None,
    "last_scan_error": None,
    "last_scan_error_at": None,
    "last_scan_error_count": 0,
}

# Forecast calculations are CPU-heavy. Keep the last valid result in memory and
# refresh both engines in one background worker; HTTP requests must never train
# models or run Monte Carlo simulations synchronously.
_FORECAST_CACHE_LOCK = RLock()
_FORECAST_REFRESH_THREAD: Thread | None = None
_FORECAST_REFRESH_AGAIN = False
_FORECAST_CACHE: dict[str, dict[str, Any]] = {
    "statistical": {"data": None, "signature": None, "generated_at_ms": None,
                    "running": False, "state": "IDLE", "reason": None},
    "predictive_ai": {"data": None, "signature": None, "generated_at_ms": None,
                      "running": False, "state": "IDLE", "reason": None},
}


def _forecast_signature(snapshot: dict[str, Any] | None) -> tuple:
    """Fingerprint every input that can change either forecast engine."""
    source = snapshot or {}
    bars = source.get("bars") or {}
    bar_state = []
    for symbol in ("EURUSD", "GBPUSD"):
        symbol_bars = bars.get(symbol) or {}
        for timeframe in ("M15", "H1", "H4", "D1"):
            rows = symbol_bars.get(timeframe) or []
            tail = tuple(
                tuple(str(row.get(key)) for key in ("ts", "timestamp", "open", "high", "low", "close"))
                for row in rows[-3:] if isinstance(row, dict)
            )
            last_ts = 0
            if rows and isinstance(rows[-1], dict):
                try:
                    last_ts = int(rows[-1].get("ts", rows[-1].get("timestamp", 0)) or 0)
                except (TypeError, ValueError):
                    last_ts = 0
            bar_state.append((symbol, timeframe, len(rows), last_ts, tail))

    dxy = source.get("dxy") or {}
    dxy_state = tuple(str(dxy.get(key)) for key in
                      ("status", "trend", "value", "timeframe", "ts", "source"))
    news = source.get("news") or {}
    events = []
    for event in news.get("events") or []:
        if not isinstance(event, dict):
            continue
        events.append(tuple(str(event.get(key)) for key in (
            "currency", "impact", "event_at_ms", "provider_event_id", "name",
            "actual", "forecast", "previous", "status"
        )))
    news_state = (
        str(news.get("status")), str(news.get("source")), str(news.get("checked_at")),
        str(news.get("coverage_complete")), str(news.get("truncated")),
        str(news.get("coverage_start_ms")), str(news.get("coverage_end_ms")),
        tuple(sorted(events)),
    )
    return ("bars", tuple(bar_state), "dxy", dxy_state, "news", news_state)


def _forecast_result_valid(engine: str, result: dict[str, Any]) -> bool:
    symbols = result.get("symbols") or {}
    if engine == "statistical":
        return any(isinstance(item, dict) and item.get("state") == "FORECAST_AVAILABLE"
                   and bool(item.get("horizons")) for item in symbols.values())
    # Each AI horizon has its own native timeframe and minimum continuous
    # history. Retain a result as soon as at least one horizon was evaluated.
    return any(
        isinstance(item, dict)
        and isinstance(item.get("horizon_readiness"), dict)
        and any(isinstance(readiness, dict) and readiness.get("ready") is True
                for readiness in item["horizon_readiness"].values())
        and isinstance(item.get("horizons"), dict) and bool(item.get("horizons"))
        for item in symbols.values()
    )


def _forecast_refresh_worker() -> None:
    global _FORECAST_REFRESH_THREAD, _FORECAST_REFRESH_AGAIN
    while True:
        with _lock:
            snapshot = copy.deepcopy(_state.get("snapshot"))
        signature = _forecast_signature(snapshot)
        has_m15 = isinstance(snapshot, dict) and any(
            bool(((snapshot.get("bars") or {}).get(symbol) or {}).get("M15"))
            for symbol in ("EURUSD", "GBPUSD")
        )
        if not has_m15:
            with _FORECAST_CACHE_LOCK:
                for slot in _FORECAST_CACHE.values():
                    slot["running"] = False
                    slot["state"] = "WAITING_FOR_MARKET_DATA"
                    slot["reason"] = "داده تاریخی M15 هنوز دریافت نشده است."
                _FORECAST_REFRESH_THREAD = None
            return

        history = (snapshot.get("forecast_history") or {}).get("source", "historical FX feed")
        raw_snapshot = snapshot
        try:
            forecast_input = merge_persisted_market_history(raw_snapshot)
        except Exception as history_error:
            forecast_input = raw_snapshot
            print("Forecast history merge failed: " + type(history_error).__name__)
        for engine, calculate in (("statistical", forecast_snapshot),
                                  ("predictive_ai", predictive_ai_snapshot)):
            try:
                result = calculate(forecast_input)
                try:
                    result = record_and_resolve(engine, result, raw_snapshot)
                except Exception as calibration_error:
                    # Calibration storage failure must not discard a valid raw forecast.
                    result["calibration_status"] = "COLLECTING"
                    result["calibration_storage_error"] = type(calibration_error).__name__
                for item in (result.get("symbols") or {}).values():
                    if engine == "statistical":
                        for horizon in (item.get("horizons") or {}).values():
                            horizon["recommendation"] = statistical_recommendation(horizon)
                    else:
                        reversal = item.get("reversal_risk_pct", 100)
                        for horizon in (item.get("horizons") or {}).values():
                            horizon["recommendation"] = ai_recommendation(horizon, reversal)
                result["source_snapshot_available"] = True
                result["history_source"] = history
                result["execution_enabled"] = False
                result["generated_at_ms"] = int(time.time() * 1000)
                valid = _forecast_result_valid(engine, result)
                with _FORECAST_CACHE_LOCK:
                    slot = _FORECAST_CACHE[engine]
                    slot["running"] = False
                    slot["signature"] = signature
                    slot["last_attempt_at_ms"] = result["generated_at_ms"]
                    if valid:
                        slot["data"] = result
                        slot["generated_at_ms"] = result["generated_at_ms"]
                        slot["state"] = "READY"
                        slot["reason"] = None
                    else:
                        # Keep the last valid forecast; a WAIT/SILENCE refresh
                        # is status information, not a reason to erase the chart.
                        slot["state"] = "STALE" if slot.get("data") else "WAITING_FOR_VALID_DATA"
                        slot["reason"] = result.get("reason") or "مدل هنوز داده کافی یا پیش‌بینی معتبر ندارد."
            except Exception as exc:
                with _FORECAST_CACHE_LOCK:
                    slot = _FORECAST_CACHE[engine]
                    slot["running"] = False
                    slot["state"] = "STALE" if slot.get("data") else "ERROR"
                    slot["reason"] = type(exc).__name__
                print("Forecast engine " + engine + " failed: " + type(exc).__name__)

        with _FORECAST_CACHE_LOCK:
            if _FORECAST_REFRESH_AGAIN:
                _FORECAST_REFRESH_AGAIN = False
                for slot in _FORECAST_CACHE.values():
                    slot["running"] = True
                continue
            _FORECAST_REFRESH_THREAD = None
            return


def _schedule_forecast_refresh(force: bool = False) -> None:
    global _FORECAST_REFRESH_THREAD, _FORECAST_REFRESH_AGAIN
    with _lock:
        snapshot = copy.deepcopy(_state.get("snapshot"))
    if not isinstance(snapshot, dict):
        return
    signature = _forecast_signature(snapshot)
    if not any(
        bool(((snapshot.get("bars") or {}).get(symbol) or {}).get("M15"))
        for symbol in ("EURUSD", "GBPUSD")
    ):
        return
    with _FORECAST_CACHE_LOCK:
        if _FORECAST_REFRESH_THREAD is not None and _FORECAST_REFRESH_THREAD.is_alive():
            if force or any(slot.get("signature") != signature for slot in _FORECAST_CACHE.values()):
                _FORECAST_REFRESH_AGAIN = True
            return
        needs_refresh = force or any(slot.get("data") is None or slot.get("signature") != signature
                                     for slot in _FORECAST_CACHE.values())
        if not needs_refresh:
            return
        for slot in _FORECAST_CACHE.values():
            slot["running"] = True
            slot["state"] = "COMPUTING"
            slot["reason"] = None
        _FORECAST_REFRESH_AGAIN = False
        _FORECAST_REFRESH_THREAD = Thread(target=_forecast_refresh_worker,
                                          name="fx-forecast-model-refresh", daemon=True)
        _FORECAST_REFRESH_THREAD.start()


def _forecast_api_payload(engine: str) -> dict[str, Any]:
    _schedule_forecast_refresh()
    with _lock:
        snapshot = _state.get("snapshot")
        signature = _forecast_signature(snapshot if isinstance(snapshot, dict) else None)
    with _FORECAST_CACHE_LOCK:
        slot = copy.deepcopy(_FORECAST_CACHE[engine])
    data = slot.get("data")
    if isinstance(data, dict):
        data["refresh_in_progress"] = bool(slot.get("running"))
        data["cache_state"] = slot.get("state")
        data["cache_is_stale"] = slot.get("signature") != signature
        data["cache_reason"] = slot.get("reason")
        data["execution_enabled"] = False
        return data
    model_name = "probabilistic-forecast-v1.0" if engine == "statistical" else "elia-predictive-ai-v1.1-mtf"
    return {"engine": model_name, "state": "COMPUTING" if slot.get("running") else "WAIT",
            "symbols": {}, "refresh_in_progress": bool(slot.get("running")),
            "cache_state": slot.get("state"), "cache_reason": slot.get("reason") or
            "داده دریافت شده؛ موتور در پس‌زمینه در حال محاسبه پیش‌بینی است.",
            "execution_enabled": False}


class SnapshotBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quotes: dict[str, Any]
    dxy: dict[str, Any]
    news: dict[str, Any]
    bars: dict[str, Any]

@app.get("/api/forecast/data-status")
def forecast_data_status():
    """Expose the real historical candle count and ingestion lifecycle for both forecast engines."""
    with _lock:
        snapshot = _state.get("snapshot")
        history = snapshot.get("forecast_history", {}) if isinstance(snapshot, dict) else {}
        bars = snapshot.get("bars", {}) if isinstance(snapshot, dict) else {}
        counts = {symbol: {
            timeframe: len(((bars.get(symbol) or {}).get(timeframe) or []))
            for timeframe in ("M15", "H1", "H4", "D1")
        } for symbol in ("EURUSD", "GBPUSD")}
        counts_by_timeframe = {
            timeframe: {symbol: counts[symbol][timeframe] for symbol in counts}
            for timeframe in ("M15", "H1", "H4", "D1")
        }
    with _dukascopy_guard:
        running = bool(_dukascopy_thread and _dukascopy_thread.is_alive())
        provider_state = dict(_dukascopy_status)
    return {"source": history.get("source", "Dukascopy"),
            "status": provider_state.get("status", history.get("status", "DOWNLOADING" if running else "NOT_STARTED")),
            "updated_at": provider_state.get("updated_at") or history.get("updated_at"),
            "source": provider_state.get("source") or history.get("source"),
            "last_error": provider_state.get("last_error"),
            "provider_bars_m15": provider_state.get("bars", {}),
            "bars_m15": counts_by_timeframe["M15"], "bars_h1": counts_by_timeframe["H1"], "bars_h4": counts_by_timeframe["H4"], "bars_d1": counts_by_timeframe["D1"], "worker_running": running,
            "forecast_engines": {name: {"state": slot.get("state"),
                "generated_at_ms": slot.get("generated_at_ms"),
                "refresh_in_progress": slot.get("running"),
                "has_last_valid_result": isinstance(slot.get("data"), dict)}
                for name, slot in _FORECAST_CACHE.items()},
            "minimum_statistical": 160, "minimum_predictive_ai": 174,
            "minimum_statistical_by_horizon": {
                "6h": {"timeframe": "M15", "bars": 160},
                "24h": {"timeframe": "M15", "bars": 160},
                "3d": {"timeframe": "H1", "bars": 160},
                "7d": {"timeframe": "H4", "bars": 160},
                "14d": {"timeframe": "H4", "bars": 160},
                "30d": {"timeframe": "H4", "bars": 180},
            },
            "minimum_predictive_ai_by_horizon": {
                "30m": {"timeframe": "M15", "bars": 174},
                "4h": {"timeframe": "M15", "bars": 188},
                "24h": {"timeframe": "H4", "bars": 178},
            },
            "execution_enabled": False}


@app.get("/api/forecast")
def multi_horizon_forecast():
    """Return the last valid statistical forecast immediately; compute updates in background."""
    _start_dukascopy_history()
    return _forecast_api_payload("statistical")


@app.get("/api/predictive-ai")
def independent_predictive_ai():
    """Return the last valid predictive-AI result immediately; never train synchronously in a request."""
    _start_dukascopy_history()
    return _forecast_api_payload("predictive_ai")

@app.get("/api/candles/integrity")
def candle_integrity_status():
    """Read-only fail-closed audit of the currently supplied candle snapshot."""
    with _lock:
        snapshot = _state.get("snapshot")
    result = evaluate_scan_candle_gate(snapshot, now_ms=int(time.time() * 1000))
    return result


@app.get("/api/provider/control-plane/status")
def provider_control_plane_status():
    """Credential-free local lifecycle governance; does not contact providers."""
    return _provider_control_plane.status()


@app.get("/api/integration/status")
def integration_status():
    """Read-only integration evidence; never reports live readiness without verified inputs."""
    return _integration_runtime.status()


@app.get("/api/operations/rate-limit-metrics")
def rate_limit_metrics():
    """Operational counters only; no client IPs or secret values are exposed."""
    metrics = getattr(_action_limiter, "metrics", None)
    if metrics is None:
        return {"backend": "process_memory", "metrics_available": False}
    return {"backend": "sqlite_single_replica", "metrics_available": True, **metrics()}


@app.get("/healthz")
def container_health():
    """Liveness only: process is responding; dependencies are intentionally not checked."""
    return {"ok": True}


@app.get("/readyz")
def container_readiness():
    """Readiness probe: fail closed when durable storage is unavailable."""
    storage = storage_status()
    return JSONResponse(
        status_code=200 if storage["ok"] else 503,
        content={"ok": bool(storage["ok"]), "probe": "readiness"},
    )


@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")

@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(Path(__file__).parent / "static" / "manifest.webmanifest", media_type="application/manifest+json")

@app.get("/sw.js")
def service_worker():
    # Root scope is required for an installable app shell.
    return FileResponse(Path(__file__).parent / "static" / "sw.js", media_type="application/javascript",
                        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})



def _get_finance_calendar_client() -> FinanceCalendarClient | None:
    """Create the news client only when the user has configured a server-side key."""
    global _finance_calendar_client
    if not __import__("os").environ.get("FC_API_KEY", "").strip():
        return None
    with _finance_calendar_guard:
        if _finance_calendar_client is None:
            _finance_calendar_client = FinanceCalendarClient()
        return _finance_calendar_client


def _get_dxy_client() -> RealMarketDxyClient | None:
    """Create the DXY client only when a server-side provider key exists."""
    global _dxy_client
    if not __import__("os").environ.get("REALMARKETAPI_KEY", "").strip():
        return None
    with _dxy_guard:
        if _dxy_client is None:
            _dxy_client = RealMarketDxyClient()
        return _dxy_client


def _refresh_dxy() -> None:
    """Refresh sourced DXY context and its independent closed H1 chart history."""
    now_ms = int(time.time() * 1000)
    client = _get_dxy_client()
    quote_client = client if client is not None else _get_biquote_dxy_client()
    try:
        result = quote_client.fetch(now_ms=now_ms)
    except Exception:
        result = {"status": "unknown", "trend": "UNKNOWN", "value": None,
                  "timeframe": "D1", "method": "BiQuote DXY daily change",
                  "ts": None, "source": "BiQuote DXY",
                  "reason": "خطای دریافت DXY؛ تأیید شاخص دلار متوقف شد"}
    try:
        candles = _get_biquote_dxy_client().fetch_candles("1h", 168)
    except Exception as exc:
        candles = {"valid": False, "symbol": "DXY", "timeframe": "H1",
                   "source": "BiQuote OHLC", "candles": [],
                   "reason": f"تاریخچه DXY دریافت نشد: {str(exc)[:120]}"}
    with _lock:
        snapshot = _state.get("snapshot")
        if not isinstance(snapshot, dict):
            snapshot = {"quotes": {}, "news": {"status": "unknown", "checked_at": None, "source": None}, "bars": {}}
        previous_dxy = snapshot.get("dxy")
        result_valid, _ = validate_dxy_context(result, now_ms)
        previous_valid, _ = validate_dxy_context(previous_dxy, now_ms)
        dxy_state = "received" if result_valid else "unverified"
        if not result_valid and previous_valid:
            # A short provider timeout must not erase a still-fresh last-known-good DXY.
            provider_reason = result.get("reason") or "دریافت جدید DXY ناموفق بود"
            result = dict(previous_dxy)
            result["refresh_status"] = "cached_valid_fallback"
            result["last_refresh_attempt_at_ms"] = now_ms
            result["last_refresh_error"] = provider_reason
            dxy_state = "cached_valid"
        new_candles = candles.get("candles", []) if candles.get("valid") else []
        previous_candles = snapshot.get("dxy_candles") or []
        candles_state = "received" if candles.get("valid") else "unverified"
        if not new_candles and previous_candles:
            new_candles = previous_candles
            candles_state = "cached_valid"
        snapshot["dxy"] = result
        snapshot["dxy_candles"] = new_candles
        snapshot["provider_status"] = {
            **(snapshot.get("provider_status") or {}),
            "dxy": dxy_state,
            "dxy_source": result.get("source"),
            "dxy_checked_at": now_ms,
            "dxy_candles": candles_state,
            "complete_for_signals": False,
        }
        _state["snapshot"] = snapshot
    _schedule_forecast_refresh()


def _start_dxy_refresh() -> str:
    """Refresh DXY at most every five minutes using paid provider or keyless BiQuote."""
    global _dxy_refresh_thread, _last_dxy_refresh_started_ms
    now_ms = int(time.time() * 1000)
    with _dxy_guard:
        if _dxy_refresh_thread is not None and _dxy_refresh_thread.is_alive():
            return "به‌روزرسانی DXY در حال انجام است."
        if now_ms - _last_dxy_refresh_started_ms < DXY_REVALIDATION_INTERVAL_MS:
            return "اعتبارسنجی DXY هنوز تازه است؛ درخواست جدید ارسال نشد."
        _last_dxy_refresh_started_ms = now_ms
        _dxy_refresh_thread = Thread(target=_refresh_dxy, name="fx-dxy-refresh", daemon=True)
        _dxy_refresh_thread.start()
    return "به‌روزرسانی قیمت و تاریخچه کندلی DXY از منبع معتبر آغاز شد."


def _refresh_finance_calendar() -> None:
    """Fetch the paid full calendar when configured, otherwise use the documented multi-feed fallback."""
    client = _get_finance_calendar_client()
    now_ms = int(time.time() * 1000)
    if client is None:
        fallback = _get_biquote_calendar_client().fetch(now_ms=now_ms)
        news = dict(fallback)
        news["status"] = "clear" if fallback.get("coverage_complete") is True and fallback.get("truncated") is False else "unknown"
        news["reason"] = fallback.get("reason", "تقویم تکمیلی در وضعیت نامشخص است")
        with _lock:
            snapshot = _state.get("snapshot")
            if not isinstance(snapshot, dict):
                snapshot = {"quotes": {}, "dxy": {"trend": "UNKNOWN", "ts": None, "source": None}, "bars": {}}
            snapshot["news"] = news
            snapshot["provider_status"] = {**(snapshot.get("provider_status") or {}),
                "news": "received" if news["status"] == "clear" else "unverified",
                "news_source": news.get("source"), "news_checked_at": now_ms,
                "complete_for_signals": False}
            _state["snapshot"] = snapshot
        _schedule_forecast_refresh()
        return
    eur = client.fetch("EURUSD", now_ms=now_ms)
    gbp = client.fetch("GBPUSD", now_ms=now_ms)
    events_by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
    for event in (eur.get("events", []) if isinstance(eur, dict) else []) + (gbp.get("events", []) if isinstance(gbp, dict) else []):
        if not isinstance(event, dict):
            continue
        key = (event.get("currency"), event.get("provider_event_id"), event.get("event_at_ms"), event.get("name"))
        events_by_key[key] = event
    both_clear = eur.get("status") == "clear" and gbp.get("status") == "clear"
    news = dict(eur)
    news.update({
        "status": "clear" if both_clear else "unknown",
        "checked_at": now_ms,
        "coverage_complete": bool(eur.get("coverage_complete") and gbp.get("coverage_complete")),
        "truncated": bool(eur.get("truncated", True) or gbp.get("truncated", True)),
        "events": list(events_by_key.values()),
        "reason": "تقویم EUR/USD و GBP/USD بررسی شد" if both_clear else "تقویم برای هر دو جفت‌ارز کامل و معتبر نیست؛ خبرها تأیید نمی‌شوند",
        "pair_status": {"EURUSD": eur.get("status"), "GBPUSD": gbp.get("status")},
    })
    with _lock:
        snapshot = _state.get("snapshot")
        if not isinstance(snapshot, dict):
            snapshot = {"quotes": {}, "dxy": {"trend": "UNKNOWN", "ts": None, "source": None}, "bars": {}}
        snapshot["news"] = news
        snapshot["provider_status"] = {
            **(snapshot.get("provider_status") or {}),
            "news": "received" if both_clear else "unverified",
            "news_source": "Finance Calendar",
            "news_checked_at": now_ms,
            "complete_for_signals": False,
        }
        _state["snapshot"] = snapshot
    _schedule_forecast_refresh()


def _start_finance_calendar_refresh() -> str:
    """Start a background news revalidation at most every four minutes."""
    global _news_refresh_thread, _last_news_refresh_started_ms
    if _get_finance_calendar_client() is None:
        now_ms = int(time.time() * 1000)
        _get_biquote_calendar_client()
        with _finance_calendar_guard:
            if _news_refresh_thread is not None and _news_refresh_thread.is_alive():
                return "به‌روزرسانی تقویم اقتصادی در حال انجام است."
            if now_ms - _last_news_refresh_started_ms < NEWS_REVALIDATION_INTERVAL_MS:
                return "اعتبارسنجی محلی تقویم هنوز تازه است؛ درخواست جدید ارسال نشد."
            _last_news_refresh_started_ms = now_ms
            _news_refresh_thread = Thread(target=_refresh_finance_calendar, name="fx-biQuote-calendar-refresh", daemon=True)
            _news_refresh_thread.start()
        return "تقویم اقتصادی چندمنبعی BiQuote بدون کلید فعال شد؛ رویدادهای نامعتبر همچنان سیگنال را مسدود می‌کنند."
    now_ms = int(time.time() * 1000)
    with _finance_calendar_guard:
        if _news_refresh_thread is not None and _news_refresh_thread.is_alive():
            return "به‌روزرسانی تقویم اقتصادی در حال انجام است."
        if now_ms - _last_news_refresh_started_ms < NEWS_REVALIDATION_INTERVAL_MS:
            return "اعتبارسنجی محلی تقویم هنوز تازه است؛ درخواست جدید ارسال نشد."
        _last_news_refresh_started_ms = now_ms
        _news_refresh_thread = Thread(target=_refresh_finance_calendar, name="fx-news-refresh", daemon=True)
        _news_refresh_thread.start()
    return "درخواست بررسی تقویم اقتصادی در پس‌زمینه آغاز شد؛ تا تأیید کامل داده‌ها، فیلتر خبر مسدود می‌ماند."


def _accept_dukascopy_candles(candles: dict[str, list[dict[str, Any]]], source: str = "Dukascopy") -> None:
    """Merge validated historical M15 candles and persist them for restart recovery."""
    try:
        save_forecast_candles(candles, source=source)
    except Exception as exc:
        print("Forecast candle cache persistence failed: " + type(exc).__name__)
    with _lock:
        snapshot = _state.get("snapshot")
        if not isinstance(snapshot, dict):
            snapshot = {"quotes": {}, "dxy": {"trend": "UNKNOWN", "ts": None, "source": None},
                        "news": {"status": "unknown", "checked_at": None, "source": None}, "bars": {}}
        bars = snapshot.setdefault("bars", {})
        for symbol, rows in (candles or {}).items():
            current = (bars.get(symbol) or {}).get("M15", [])
            merged = {int(r.get("ts", 0)): dict(r) for r in current if isinstance(r, dict)}
            for row in rows:
                merged[int(row["ts"])] = dict(row)
            bars.setdefault(symbol, {})["M15"] = [merged[k] for k in sorted(merged)][-1800:]
        snapshot["forecast_history"] = {"source": source, "status": "received",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "bars": {s: len(rows) for s, rows in candles.items()}}
        _state["snapshot"] = snapshot
    _schedule_forecast_refresh()

def _dukascopy_history_worker(stop_event: Event) -> None:
    while not stop_event.is_set():
        with _dukascopy_guard:
            _dukascopy_status["status"] = "DOWNLOADING"
            _dukascopy_status["last_error"] = None
        try:
            # Fetch each pair independently. A partial Yahoo response must not
            # discard the other pair's history; supplement only short pairs with
            # up to 30 calendar days of real Dukascopy ticks.
            combined: dict[str, list[dict[str, Any]]] = {"EURUSD": [], "GBPUSD": []}
            source_parts = []
            try:
                yahoo = fetch_yahoo_m15()
                for symbol in combined:
                    combined[symbol].extend(yahoo.get(symbol, []))
                if any(combined[s] for s in combined):
                    source_parts.append("Yahoo Finance")
            except Exception as exc:
                print("Yahoo M15 history partial/unavailable: " + type(exc).__name__)

            # The statistical engine needs 160 continuous M15 bars; predictive
            # AI has its own M15/D1 per-horizon requirements. Do not hammer
            # Dukascopy for 520 bars when Yahoo already supplies enough history.
            deficient = [s for s in combined if len(_continuous_m15_tail(combined[s])) < 160]
            if deficient:
                try:
                    dukascopy = fetch_dukascopy_m15(days=30)
                    for symbol in deficient:
                        combined[symbol].extend(dukascopy.get(symbol, []))
                    if any(dukascopy.get(s) for s in deficient):
                        source_parts.append("Dukascopy 30d")
                except Exception as exc:
                    print("Dukascopy M15 supplement failed: " + type(exc).__name__)

            candles = {s: _continuous_m15_tail(combined[s]) for s in combined}
            counts = {s: len(candles[s]) for s in combined}
            source = " + ".join(source_parts) if source_parts else "historical FX providers"
            if any(counts.values()):
                _accept_dukascopy_candles(candles, source=source)
            complete = all(counts[s] >= 160 for s in combined)
            status = "READY" if complete else ("PARTIAL" if any(counts.values()) else "INSUFFICIENT_HISTORY")
            note = None if complete else "160 uninterrupted real M15 candles are not yet available for both pairs"
            with _dukascopy_guard:
                _dukascopy_status.update({"status": status, "source": source,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "bars": counts, "last_error": note})
            print("Forecast history " + status + " from " + source + ": " + str(counts))
        except Exception as exc:
            with _dukascopy_guard:
                _dukascopy_status.update({"status": "ERROR", "last_error": type(exc).__name__})
            print("Forecast history refresh failed: " + type(exc).__name__)
        stop_event.wait(DUKASCOPY_REFRESH_SECONDS)

def _start_dukascopy_history() -> str:
    global _dukascopy_thread
    with _dukascopy_guard:
        if _dukascopy_thread is not None and _dukascopy_thread.is_alive():
            return "Dukascopy history worker is running."
        _dukascopy_stop.clear()
        _dukascopy_thread = Thread(target=_dukascopy_history_worker, args=(_dukascopy_stop,),
                                   name="fx-dukascopy-history", daemon=True)
        _dukascopy_thread.start()
    return "Dukascopy history worker started."

@app.on_event("startup")
def start_forecast_data_services() -> None:
    """Start independent forecast ingestion even when the signal scanner is stopped."""
    cached = load_forecast_candles()
    if cached:
        counts = {symbol: len(rows) for symbol, rows in cached.items()}
        print("Loaded persistent forecast M15 history: " + str(counts))
        _accept_dukascopy_candles(cached)
    else:
        print("No persistent forecast M15 history found; a fresh provider download is required.")
    _start_dukascopy_history()
    _start_tiingo_stream()
    _start_dxy_refresh()
    _start_finance_calendar_refresh()
    _start_position_risk_guardian()
    _start_shadow_scan_worker()

def _accept_tiingo_quote(symbol: str, quote: dict[str, Any]) -> None:
    """Merge a fresh stream quote into the latest snapshot without inventing context."""
    with _lock:
        snapshot = _state.get("snapshot")
        if not isinstance(snapshot, dict):
            snapshot = {"quotes": {}, "dxy": {"trend": "UNKNOWN", "ts": None, "source": None},
                        "news": {"status": "unknown", "checked_at": None, "source": None}, "bars": {}}
        snapshot.setdefault("quotes", {})[symbol] = dict(quote)
        _state["snapshot"] = snapshot


def _accept_tiingo_candles(candles: dict[str, dict[str, list[dict[str, Any]]]]) -> None:
    """Merge a successful historical candle refresh without inventing DXY/news."""
    with _lock:
        snapshot = _state.get("snapshot")
        if not isinstance(snapshot, dict):
            snapshot = {"quotes": {},
                        "dxy": {"trend": "UNKNOWN", "ts": None, "source": None},
                        "news": {"status": "unknown", "checked_at": None, "source": None},
                        "bars": {}}
        existing_bars = snapshot.setdefault("bars", {})
        for symbol, frames in candles.items():
            existing_symbol = existing_bars.setdefault(symbol, {})
            for timeframe, rows in frames.items():
                current = existing_symbol.get(timeframe, [])
                if timeframe == "M15" and len(current) > len(rows):
                    continue
                existing_symbol[timeframe] = rows
        snapshot["provider_status"] = {
            **(snapshot.get("provider_status") or {}),
            "candles": "received",
            "dxy": (snapshot.get("provider_status") or {}).get("dxy", "not_connected"),
            "news": (snapshot.get("provider_status") or {}).get("news", "not_connected"),
            "complete_for_signals": False,
            "note": "Tiingo FX candles only; DXY/news status is maintained by independent providers.",
        }
        _state["snapshot"] = snapshot
    _schedule_forecast_refresh()


def _start_tiingo_stream() -> str:
    global _tiingo_stream, _tiingo_candles, _biquote_fx_feed
    if not __import__("os").environ.get("TIINGO_API_TOKEN", "").strip():
        with _tiingo_guard:
            if _biquote_fx_feed is None:
                _biquote_fx_feed = BiQuoteFxFeed(on_quote=_accept_tiingo_quote, on_candles=_accept_tiingo_candles)
            try:
                _biquote_fx_feed.start()
            except Exception as exc:
                return f"جریان جایگزین قیمت شروع نشد: {type(exc).__name__}"
        return "کلید Tiingo موجود نیست؛ جریان زنده و کندل‌های بسته از BiQuote بدون کلید فعال شد."
    with _tiingo_guard:
        if _tiingo_stream is None:
            _tiingo_stream = TiingoFxStream(on_quote=_accept_tiingo_quote)
        try:
            _tiingo_stream.start()
        except TiingoError as exc:
            return f"اتصال قیمت شروع نشد: {exc}"
        if _tiingo_candles is None:
            _tiingo_candles = TiingoCandleManager(on_candles=_accept_tiingo_candles)
        try:
            _tiingo_candles.start()
        except TiingoError as exc:
            return f"جریان قیمت درخواست شد؛ دریافت کندل شروع نشد: {exc}"
    return "درخواست WebSocket قیمت و دریافت دوره‌ای کندل‌ها ارسال شد؛ تا تأیید همه ورودی‌ها وضعیت WAIT حفظ می‌شود."


def _stop_tiingo_stream() -> None:
    global _biquote_fx_feed
    with _tiingo_guard:
        stream = _tiingo_stream
        candles = _tiingo_candles
        fallback = _biquote_fx_feed
        _biquote_fx_feed = None
    if stream is not None:
        stream.stop()
    if candles is not None:
        candles.stop()
    if fallback is not None:
        fallback.stop()


@app.get("/api/provider/tiingo/status")
def tiingo_status():
    with _tiingo_guard:
        stream = _tiingo_stream
        candles = _tiingo_candles
    configured = bool(__import__("os").environ.get("TIINGO_API_TOKEN", "").strip())
    quote_status = stream.status() if stream is not None else {"connected": False, "started": False}
    candle_status = candles.status() if candles is not None else {"started": False, "refresh_count": 0}
    fallback_status = _biquote_fx_feed.status() if _biquote_fx_feed is not None else {"provider": "BiQuote FX", "connected": False, "started": False}
    return {
        "configured": configured,
        "started": bool(quote_status.get("connected") or candle_status.get("started") or fallback_status.get("started")),
        "connected": bool(quote_status.get("connected") or fallback_status.get("connected")),
        "quotes": quote_status,
        "candles": candle_status,
        "supplemental_fallback": fallback_status,
        "message": "وضعیت قیمت و کندل مستقل گزارش شده است؛ وضعیت DXY و اخبار جداگانه بررسی می‌شود.",
    }


@app.get("/api/provider/dxy/status")
def realmarketapi_dxy_status():
    client = _get_dxy_client()
    if client is None:
        return {"provider": "RealMarketAPI:DXY", "configured": False, "status": "missing_api_key",
                "cache_fresh": False, "api_key_exposed": False,
                "message": "کلید DXY تنظیم نشده است؛ تأیید شاخص دلار در وضعیت نامشخص باقی می‌ماند."}
    result = client.status()
    with _lock:
        snapshot = _state.get("snapshot")
        dxy = snapshot.get("dxy", {}) if isinstance(snapshot, dict) else {}
    result.update({"last_dxy_status": dxy.get("status"), "last_dxy_trend": dxy.get("trend"),
                   "last_dxy_ts": dxy.get("ts"), "api_key_exposed": False})
    return result


@app.get("/api/provider/news/status")
def finance_calendar_status():
    client = _get_finance_calendar_client()
    if client is None:
        return {"provider": "Finance Calendar", "configured": False, "status": "missing_api_key",
                "cache_fresh": False, "api_key_exposed": False,
                "message": "کلید سرویس اخبار تنظیم نشده است؛ تقویم زنده در دسترس نیست."}
    result = client.status()
    result["message"] = "وضعیت اتصال و حافظه موقت تقویم؛ اعتبار نهایی با فیلتر اخبار بررسی می‌شود."
    return result


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class RegisterBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=12, max_length=128)


class ChangePasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class ChangeUsernameBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=128)
    new_username: str = Field(min_length=3, max_length=32)


class AdminPasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_password: str = Field(min_length=12, max_length=128)


class UserEnabledBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


def _auth_rate_limit(request: Request, key: str, limit: int, window: int) -> None:
    peer = request.client.host if request.client else "unknown"
    now = time.time()
    bucket = f"{key}:{peer}"
    with _login_attempts_lock:
        recent = [t for t in _login_attempts.get(bucket, []) if now - t < window]
        if len(recent) >= limit:
            _login_attempts[bucket] = recent
            raise HTTPException(status_code=429, detail="تعداد درخواست‌ها زیاد است؛ کمی بعد دوباره تلاش کنید.")
        recent.append(now)
        _login_attempts[bucket] = recent


def _require_admin(request: Request) -> str:
    if getattr(request.state, "auth_role", "user") != "admin":
        raise HTTPException(status_code=403, detail="این بخش فقط برای مدیر سامانه است.")
    return str(getattr(request.state, "auth_user", ""))


@app.post("/api/auth/register")
def register(body: RegisterBody, request: Request):
    """Public user registration; newly created accounts never receive admin privileges."""
    _auth_rate_limit(request, "register", 5, 3600)
    if body.username.strip().casefold() == __import__("os").environ.get("FX_ADMIN_USERNAME", "").strip().casefold():
        raise HTTPException(status_code=409, detail="این نام کاربری برای حساب مدیر رزرو شده است.")
    try:
        user = create_user(body.username, body.password, role="user")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except __import__("sqlite3").IntegrityError:
        raise HTTPException(status_code=409, detail="این نام کاربری قبلاً ثبت شده است.")
    except OSError:
        raise HTTPException(status_code=503, detail="ذخیره حساب در سرور در دسترس نیست.")
    return {"created": True, "username": user["username"], "role": user["role"],
            "message": "حساب ساخته شد؛ اکنون می‌توانید وارد شوید."}


@app.post("/api/auth/login")
def login(body: LoginBody, request: Request):
    """Authenticate a persistent account and issue a revocable role-bound token."""
    _auth_rate_limit(request, "login", 8, 300)
    try:
        if not auth_configured() or not authenticate_password(body.username, body.password):
            raise HTTPException(status_code=401, detail="نام کاربری یا گذرواژه نادرست است.")
        result = issue_token(body.username)
        with _login_attempts_lock:
            _login_attempts.pop(f"login:{request.client.host if request.client else 'unknown'}", None)
        return result
    except (OSError, __import__("sqlite3").Error, ValueError):
        raise HTTPException(status_code=503, detail="ذخیره نشست امن در دسترس نیست؛ ورود موقتاً مسدود شد.")


@app.post("/api/auth/change-password")
def auth_change_password(body: ChangePasswordBody, request: Request):
    username = str(getattr(request.state, "auth_user", ""))
    try:
        changed = change_password(username, body.current_password, body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not changed:
        raise HTTPException(status_code=400, detail="گذرواژه فعلی درست نیست.")
    revoke_user_sessions(username)
    return {"changed": True, "sessions_revoked": True,
            "message": "گذرواژه تغییر کرد؛ برای ادامه دوباره وارد شوید."}


@app.post("/api/auth/change-username")
def auth_change_username(body: ChangeUsernameBody, request: Request):
    username = str(getattr(request.state, "auth_user", ""))
    if (getattr(request.state, "auth_role", "user") != "admin"
            and body.new_username.strip().casefold() == __import__("os").environ.get("FX_ADMIN_USERNAME", "").strip().casefold()):
        raise HTTPException(status_code=409, detail="این نام کاربری برای حساب مدیر رزرو شده است.")
    try:
        changed_username = change_username(username, body.current_password, body.new_username)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except __import__("sqlite3").IntegrityError:
        raise HTTPException(status_code=409, detail="این نام کاربری قبلاً استفاده شده است.")
    if not changed_username:
        raise HTTPException(status_code=400, detail="گذرواژه فعلی درست نیست یا حساب فعال نیست.")
    return {"changed": True, "username": changed_username, "sessions_revoked": True,
            "message": "نام کاربری تغییر کرد؛ با نام جدید دوباره وارد شوید."}


@app.get("/api/admin/users")
def admin_list_users(request: Request):
    _require_admin(request)
    return {"users": list_users()}


@app.put("/api/admin/users/{username}/password")
def admin_reset_user_password(username: str, body: AdminPasswordBody, request: Request):
    _require_admin(request)
    try:
        changed = admin_reset_password(username, body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not changed:
        raise HTTPException(status_code=404, detail="حساب کاربری پیدا نشد.")
    return {"updated": True, "username": username, "sessions_revoked": True}


@app.patch("/api/admin/users/{username}/enabled")
def admin_set_user_enabled(username: str, body: UserEnabledBody, request: Request):
    actor = _require_admin(request)
    if not body.enabled and username.casefold() == actor.casefold():
        raise HTTPException(status_code=400, detail="مدیر نمی‌تواند حساب خودش را مسدود کند.")
    if not set_user_enabled(username, body.enabled):
        raise HTTPException(status_code=404, detail="حساب کاربری پیدا نشد.")
    if not body.enabled:
        revoke_user_sessions(username)
    return {"updated": True, "username": username, "enabled": body.enabled}


@app.delete("/api/admin/users/{username}")
def admin_delete_user(username: str, request: Request):
    actor = _require_admin(request)
    if not delete_user(username, actor):
        raise HTTPException(status_code=400, detail="حذف این حساب مجاز نیست یا حساب پیدا نشد.")
    return {"deleted": True, "username": username}


@app.post("/api/auth/logout")
def logout(request: Request):
    """Revoke the current bearer session server-side."""
    auth_header = request.headers.get("authorization", "")
    scheme, _, token = auth_header.partition(" ")
    if scheme.lower() != "bearer" or not token or not revoke_token(token):
        raise HTTPException(status_code=401, detail="نشست معتبر برای خروج پیدا نشد.")
    return {"authenticated": False, "revoked": True, "message": "نشست در سرور باطل شد."}


@app.get("/api/auth/me")
def auth_me(request: Request):
    return {"authenticated": True, "username": getattr(request.state, "auth_user", None),
            "role": getattr(request.state, "auth_role", "user")}


@app.get("/api/app-contract")
def app_contract():
    """Stable read-only contract consumed by mobile clients."""
    return get_app_contract()


@app.get("/api/deployment/preflight")
def deployment_preflight_status():
    """Local diagnostic only; this endpoint never enables remote deployment."""
    return deployment_preflight()


@app.get("/api/release/readiness")
def release_readiness_status():
    """Conservative product release checklist; never grants deployment permission."""
    from auth_security import auth_configured as _auth_configured
    return build_release_readiness(
        providers=providers_status(),
        market=readiness(),
        deployment=deployment_preflight(),
        auth_configured=_auth_configured(),
        pwa_assets_present=pwa_assets_exist(ROOT),
        storage_persistent=bool((lambda state: state.get("ok") and state.get("persistence_verified"))(storage_status())),
        staging_verified=False,
        device_verified=False,
    )


@app.get("/api/operations/storage-status")
def storage_status_endpoint():
    """Read-only database and persistent-volume status; never exposes secrets."""
    return storage_status()


@app.get("/api/health")
def health():
    with _lock:
        active = _state["active"]
        has_snapshot = _state["snapshot"] is not None
        last_scan_at = _state["updated_at"]
    with _worker_guard:
        worker_alive = bool(_worker_thread and _worker_thread.is_alive())
    return {
        "ok": True,
        "service": "fx-market-analyst",
        "scan_active": active,
        "worker_alive": worker_alive,
        "has_market_snapshot": has_snapshot,
        "last_scan_at": last_scan_at,
        "last_scan_error": _state.get("last_scan_error"),
        "last_scan_error_at": _state.get("last_scan_error_at"),
        "last_scan_error_count": int(_state.get("last_scan_error_count", 0)),
        "scan_interval_seconds": SCAN_INTERVAL_SECONDS,
        "execution_enabled": False,
    }

@app.get("/api/scan/status")
def scan_status():
    """Detailed read-only lifecycle status for the PWA scan controls."""
    with _lock:
        active = bool(_state["active"])
        has_snapshot = _state["snapshot"] is not None
        last_scan_at = _state["updated_at"]
        last_error = _state.get("last_scan_error")
        last_error_at = _state.get("last_scan_error_at")
        error_count = int(_state.get("last_scan_error_count", 0))
    with _worker_guard:
        worker_alive = bool(_worker_thread and _worker_thread.is_alive())
    return {
        "active": active,
        "worker_alive": worker_alive,
        "interval_seconds": SCAN_INTERVAL_SECONDS,
        "has_market_snapshot": has_snapshot,
        "last_scan_at": last_scan_at,
        "last_error": last_error,
        "last_error_at": last_error_at,
        "error_count": error_count,
        "execution_enabled": False,
        "message": "اسکن فعال است." if active else "اسکن متوقف است.",
    }

@app.get("/api/market-status")
def market_status():
    """Expose data freshness/provenance without leaking raw candle payloads."""
    with _lock:
        snapshot = _state["snapshot"]
    if not isinstance(snapshot, dict):
        return {"connected": False, "message": "هیچ منبع بازار متصل نیست؛ قیمت زنده، M5، DXY و اخبار در دسترس نیستند."}
    now_ms = int(time.time() * 1000)
    quotes = snapshot.get("quotes") if isinstance(snapshot.get("quotes"), dict) else {}
    bars_root = snapshot.get("bars") if isinstance(snapshot.get("bars"), dict) else {}
    quote_status = {}
    for symbol in ("EURUSD", "GBPUSD"):
        q = quotes.get(symbol) if isinstance(quotes.get(symbol), dict) else {}
        try:
            age = now_ms - int(q.get("ts"))
            bid, ask = float(q.get("bid")), float(q.get("ask"))
            valid = bid > 0 and ask >= bid and age >= 0
            spread = round((ask - bid) / 0.0001, 2) if valid else None
        except (TypeError, ValueError):
            age, spread, valid = None, None, False
        symbol_bars = bars_root.get(symbol) if isinstance(bars_root.get(symbol), dict) else {}
        timeframes = {}
        for tf in ("M5", "M15", "H1", "H4", "D1"):
            rows = symbol_bars.get(tf)
            timeframes[tf] = len(rows) if isinstance(rows, list) else 0
        quote_status[symbol] = {"valid": valid, "age_ms": age, "spread_pips": spread,
                                "source": q.get("source"), "timeframes": timeframes}
    dxy = snapshot.get("dxy") if isinstance(snapshot.get("dxy"), dict) else {}
    news = snapshot.get("news") if isinstance(snapshot.get("news"), dict) else {}
    with _tiingo_guard:
        stream = _tiingo_stream
    provider = stream.status() if stream is not None else {"connected": False, "started": False}
    dxy_client = _get_dxy_client()
    dxy_provider_status = dxy_client.status() if dxy_client is not None else {"configured": False, "status": "missing_api_key"}
    return {"connected": True, "quotes": quote_status,
            "provider": provider,
            "dxy": {"status": dxy.get("status"), "trend": dxy.get("trend"), "value": dxy.get("value"),
                    "source": dxy.get("source"), "ts": dxy.get("ts"), "timeframe": dxy.get("timeframe"),
                    "method": dxy.get("method"), "reason": dxy.get("reason"),
                    "age_ms": (now_ms - dxy.get("ts")) if isinstance(dxy.get("ts"), int) else None,
                    "provider_status": dxy_provider_status},
            "news": {"status": news.get("status"), "source": news.get("source"), "checked_at": news.get("checked_at")}}

@app.get("/api/providers/status")
def providers_status():
    """Return a credential-free provider overview; key presence is not key validity."""
    import os

    with _tiingo_guard:
        stream, candles = _tiingo_stream, _tiingo_candles
    tiingo_configured = bool(os.environ.get("TIINGO_API_TOKEN", "").strip())
    stream_status = stream.status() if stream is not None else {"connected": False, "started": False}
    candle_status = candles.status() if candles is not None else {"started": False, "refresh_count": 0}
    fallback_status = _biquote_fx_feed.status() if _biquote_fx_feed is not None else {"provider": "BiQuote FX", "connected": False, "started": False}
    tiingo_connected = bool(stream_status.get("connected"))
    tiingo = {
        "provider": "Tiingo FX",
        "configured": tiingo_configured,
        "state": "connected" if tiingo_connected else ("configured_not_connected" if tiingo_configured else "missing_configuration"),
        "stream_connected": tiingo_connected,
        "stream_started": bool(stream_status.get("started")),
        "last_message_at": stream_status.get("last_message_at"),
        "reconnect_count": stream_status.get("reconnect_count", 0),
        "candles_started": bool(candle_status.get("started")),
        "candle_refresh_count": candle_status.get("refresh_count", 0),
        "supplemental_fallback": fallback_status,
        "api_key_exposed": False,
    }

    dxy_client = _get_dxy_client()
    dxy_raw = dxy_client.status() if dxy_client is not None else {"configured": False, "status": "missing_api_key", "cache_fresh": False}
    fallback_dxy = _get_biquote_dxy_client().status()
    dxy = {
        "provider": "RealMarketAPI DXY",
        "configured": bool(dxy_raw.get("configured")),
        "state": "data_cached" if dxy_raw.get("cache_fresh") else ("configured_not_verified" if dxy_raw.get("configured") else "missing_configuration"),
        "last_status": dxy_raw.get("status"),
        "cache_fresh": bool(dxy_raw.get("cache_fresh")),
        "last_success_ms": dxy_raw.get("last_success_ms"),
        "supplemental_fallback": fallback_dxy,
        "api_key_exposed": False,
    }

    news_client = _get_finance_calendar_client()
    news_raw = news_client.status() if news_client is not None else {"configured": False, "status": "missing_api_key", "cache_fresh": False}
    supplemental_calendar = _get_biquote_calendar_client().status()
    us_macro = _get_xoomar_calendar_client().status()
    news = {
        "provider": "Finance Calendar (full pair gate)",
        "configured": bool(news_raw.get("configured")),
        "state": "data_cached" if news_raw.get("cache_fresh") else ("configured_not_verified" if news_raw.get("configured") else "missing_configuration"),
        "last_status": news_raw.get("status"),
        "cache_fresh": bool(news_raw.get("cache_fresh")),
        "last_success_ms": news_raw.get("last_success_ms"),
        "supplemental": {"forex_calendar": supplemental_calendar, "us_macro": us_macro},
        "api_key_exposed": False,
    }
    # Provider transport state and usable market-quote state are deliberately
    # separate: a connected socket does not prove that both supported pairs
    # have a fresh, attributable and economically plausible quote.
    with _lock:
        snapshot = _state.get("snapshot")
    quotes = snapshot.get("quotes", {}) if isinstance(snapshot, dict) else {}
    now_ms = int(time.time() * 1000)
    quote_checks = {}
    for symbol, spread_cap in (("EURUSD", 0.8), ("GBPUSD", 1.2)):
        quote = quotes.get(symbol) if isinstance(quotes, dict) else None
        quote = quote if isinstance(quote, dict) else {}
        try:
            bid, ask = float(quote["bid"]), float(quote["ask"])
            ts = quote["ts"]
            if isinstance(ts, bool) or not isinstance(ts, int):
                raise ValueError("timestamp")
            age_ms = now_ms - ts
            spread_pips = round((ask - bid) / 0.0001, 2)
            valid = (bid > 0 and ask >= bid and age_ms >= 0 and age_ms <= 30_000
                     and isinstance(quote.get("source"), str) and bool(quote["source"].strip())
                     and spread_pips <= spread_cap)
        except (KeyError, TypeError, ValueError, OverflowError):
            age_ms, spread_pips, valid = None, None, False
        quote_checks[symbol] = {
            "fresh_and_valid": valid,
            "age_ms": age_ms,
            "spread_pips": spread_pips,
            "source": quote.get("source") if isinstance(quote.get("source"), str) else None,
        }
    fresh_symbols = [symbol for symbol, item in quote_checks.items() if item["fresh_and_valid"]]
    quote_data_state = ("both_pairs_fresh" if len(fresh_symbols) == 2 else
                        "one_pair_fresh" if len(fresh_symbols) == 1 else "no_fresh_quotes")
    providers = {"prices": tiingo, "dxy": dxy, "news": news}
    configured_count = sum(bool(x["configured"]) for x in providers.values())
    connected_count = int(tiingo_connected) + int(bool(dxy["cache_fresh"])) + int(bool(news["cache_fresh"]))
    return {
        "providers": providers,
        "quote_data": {"state": quote_data_state, "fresh_symbols": fresh_symbols,
                       "symbols": quote_checks, "max_age_ms": 30_000},
        "configured_count": configured_count,
        "verified_or_cached_count": connected_count,
        "provider_count": 3,
        "all_credentials_configured": configured_count == 3,
        "all_sources_verified": connected_count == 3,
        "credentials_exposed": False,
        "message": "اتصال منبع با کیفیت قیمت قابل استفاده یکسان نیست؛ هر نماد باید قیمت تازه، دارای منبع و با اسپرد مجاز داشته باشد.",
    }



def _get_biquote_dxy_client() -> BiQuoteDxyClient:
    global _biquote_dxy_client
    with _dxy_guard:
        if _biquote_dxy_client is None:
            _biquote_dxy_client = BiQuoteDxyClient()
        return _biquote_dxy_client


def _get_biquote_calendar_client() -> BiQuoteCalendarClient:
    global _biquote_calendar_client
    with _finance_calendar_guard:
        if _biquote_calendar_client is None:
            _biquote_calendar_client = BiQuoteCalendarClient()
        return _biquote_calendar_client


def _get_xoomar_calendar_client() -> XoomarCalendarClient:
    global _xoomar_calendar_client
    with _finance_calendar_guard:
        if _xoomar_calendar_client is None:
            _xoomar_calendar_client = XoomarCalendarClient()
        return _xoomar_calendar_client


@app.get("/api/market-context")
def market_context_data():
    """Display independently sourced DXY and US macro events; never overrides full pair news gate."""
    now_ms = int(time.time() * 1000)
    with _market_context_lock:
        cached_at = int(_market_context_cache.get("fetched_at") or 0)
        if now_ms - cached_at < 5 * 60_000 and _market_context_cache.get("dxy") is not None:
            return {**_market_context_cache, "cached": True}
    dxy_client = _get_dxy_client()
    dxy = dxy_client.fetch(now_ms=now_ms) if dxy_client is not None else _get_biquote_dxy_client().fetch(now_ms=now_ms)
    news = _get_xoomar_calendar_client().fetch(now_ms=now_ms)
    forex_calendar = _get_biquote_calendar_client().fetch(now_ms=now_ms)
    # Merge the independently timestamped DXY quote into the analysis snapshot.
    # An invalid refresh replaces prior context so stale DXY cannot silently persist.
    with _lock:
        snapshot = _state.get("snapshot")
        if not isinstance(snapshot, dict):
            snapshot = {"quotes": {}, "bars": {}, "news": {"status": "unknown", "checked_at": None, "source": None}}
        snapshot["dxy"] = dxy
        _state["snapshot"] = snapshot
    result = {"dxy": dxy, "news": news, "forex_calendar": forex_calendar, "fetched_at": now_ms, "cached": False,
              "full_pair_news_gate": "unchanged; Finance Calendar full EUR/GBP coverage remains required"}
    with _market_context_lock:
        _market_context_cache.update(result)
    return result


@app.get("/api/dxy-candles")
def dxy_candles_data(timeframe: str = "H1"):
    """Return real closed DXY candles from BiQuote without requiring a paid API key."""
    tf_map = {"M5": "5m", "M15": "15m", "H1": "1h", "H4": "4h", "D1": "1d"}
    interval = tf_map.get(timeframe.upper())
    if interval is None:
        raise HTTPException(status_code=400, detail="بازه زمانی DXY پشتیبانی نمی‌شود.")
    try:
        result = _get_biquote_dxy_client().fetch_candles(interval, 168 if interval == "1h" else 180)
        return result
    except Exception as exc:
        return {"valid": False, "symbol": "DXY", "timeframe": timeframe.upper(),
                "source": "BiQuote OHLC", "candles": [],
                "message": f"تاریخچه DXY در دسترس نیست: {str(exc)[:140]}"}


@app.get("/api/market-candles")
def market_candles_data(symbol: str = "EURUSD", timeframe: str = "M15"):
    """Return validated closed candles for one independently selected chart."""
    symbol = symbol.upper().replace("/", "")
    timeframe = timeframe.upper()
    if symbol not in ("EURUSD", "GBPUSD"):
        raise HTTPException(status_code=400, detail="نماد پشتیبانی نمی‌شود.")
    if timeframe not in ("M5", "M15", "H1", "H4", "D1"):
        raise HTTPException(status_code=400, detail="بازه زمانی پشتیبانی نمی‌شود.")
    with _lock:
        snapshot = _state.get("snapshot")
    bars = (((snapshot or {}).get("bars") or {}).get(symbol) or {}).get(timeframe) if isinstance(snapshot, dict) else None
    try:
        validated = validate_bars(bars, timeframe, int(time.time() * 1000))
        if len(validated) < 2:
            return {"valid": False, "symbol": symbol, "timeframe": timeframe,
                    "candles": [], "message": "کندل بسته و معتبر کافی دریافت نشده است."}
        return {"valid": True, "symbol": symbol, "timeframe": timeframe,
                "candles": validated[-120:], "count": min(120, len(validated)),
                "source": (((snapshot or {}).get("quotes") or {}).get(symbol) or {}).get("source")}
    except (DataError, TypeError, ValueError, KeyError) as exc:
        return {"valid": False, "symbol": symbol, "timeframe": timeframe,
                "candles": [], "message": f"داده نمودار معتبر نیست: {str(exc)[:120]}"}


@app.get("/api/market-structure")
def market_structure_data(symbol: str = "EURUSD", timeframe: str = "H1"):
    """Read-only pivot/ATR support and resistance from audited closed candles."""
    symbol = symbol.upper().replace("/", "")
    timeframe = timeframe.upper()
    if symbol not in ("EURUSD", "GBPUSD"):
        raise HTTPException(status_code=400, detail="نماد پشتیبانی نمی‌شود.")
    if timeframe not in ("M5", "M15", "H1", "H4", "D1"):
        raise HTTPException(status_code=400, detail="بازه زمانی پشتیبانی نمی‌شود.")
    with _lock:
        snapshot = _state.get("snapshot")
    bars = (((snapshot or {}).get("bars") or {}).get(symbol) or {}).get(timeframe) if isinstance(snapshot, dict) else None
    try:
        validated = validate_bars(bars, timeframe, int(time.time() * 1000))
        if len(validated) < 40:
            return {"valid": False, "symbol": symbol, "timeframe": timeframe,
                    "message": "برای محاسبه حمایت و مقاومت حداقل ۴۰ کندل معتبر لازم است."}
        result = market_structure(validated, lookback=min(120, len(validated)))
        return {"valid": True, "symbol": symbol, "timeframe": timeframe,
                "last_close": validated[-1]["close"], "source": (((snapshot or {}).get("quotes") or {}).get(symbol) or {}).get("source"),
                "calculated_at": int(time.time()*1000), **result}
    except (DataError, TypeError, ValueError, KeyError) as exc:
        return {"valid": False, "symbol": symbol, "timeframe": timeframe,
                "message": f"کندل معتبر برای تحلیل ساختار موجود نیست: {str(exc)[:140]}"}

@app.get("/api/news/effect-overlay")
def news_effect_overlay_status():
    """Lightweight five-second poll for the verified five-minute post-release effect banner."""
    with _lock:
        snapshot = copy.deepcopy(_state.get("snapshot"))
    now_ms = int(time.time() * 1000)
    if not isinstance(snapshot, dict):
        return {"generated_at_ms": now_ms, "overlays": {}, "state": "UNAVAILABLE"}
    news = snapshot.get("news") if isinstance(snapshot.get("news"), dict) else {}
    bars_root = snapshot.get("bars") if isinstance(snapshot.get("bars"), dict) else {}
    overlays = {}
    for pair in ("EURUSD", "GBPUSD"):
        symbol_bars = bars_root.get(pair) if isinstance(bars_root.get(pair), dict) else {}
        context = build_news_signal_context(news, pair, symbol_bars, now_ms)
        candidates = [event for event in context.get("events", [])
                      if event.get("impact") == "high"
                      and event.get("actual_forecast_available") is True
                      and isinstance(event.get("event_at_ms"), int)]
        candidates.sort(key=lambda event: event["event_at_ms"], reverse=True)
        overlays[pair] = (_news_effect_overlay(candidates[0], pair, now_ms)
                          if candidates else {"active": False, "state": "NO_VERIFIED_RELEASE",
                                              "effect": "UNKNOWN"})
    return {"generated_at_ms": now_ms, "overlays": overlays,
            "state": "ACTIVE" if any(x.get("active") for x in overlays.values()) else "INACTIVE",
            "execution_enabled": False}


@app.get("/api/readiness")
def readiness():
    """Explain exactly which live inputs are ready before the user scans.

    This is diagnostic only: it never turns missing data into a signal.
    Candle validation uses the same closed-bar, continuity and freshness
    validator as the strategy engine.
    """
    with _lock:
        snapshot = _state["snapshot"]
    now_ms = int(time.time() * 1000)
    if not isinstance(snapshot, dict):
        return {
            "ready": False,
            "message": "هیچ snapshot بازاری دریافت نشده است.",
            "symbols": {},
            "context": {"dxy": False, "news": False},
        }

    quotes = snapshot.get("quotes") if isinstance(snapshot.get("quotes"), dict) else {}
    bars_root = snapshot.get("bars") if isinstance(snapshot.get("bars"), dict) else {}
    dxy = snapshot.get("dxy") if isinstance(snapshot.get("dxy"), dict) else {}
    news = snapshot.get("news") if isinstance(snapshot.get("news"), dict) else {}
    dxy_ok, dxy_reason = validate_dxy_context(dxy, now_ms)
    news_checks = {
        symbol: evaluate_news_context(news, symbol, now_ms)
        for symbol in ("EURUSD", "GBPUSD")
    }
    news_ok = all(check[0] for check in news_checks.values())

    out = {}
    for symbol in ("EURUSD", "GBPUSD"):
        quote = quotes.get(symbol) if isinstance(quotes.get(symbol), dict) else {}
        quote_blockers = []
        try:
            bid, ask, ts = float(quote["bid"]), float(quote["ask"]), int(quote["ts"])
            if not (bid > 0 and ask >= bid):
                quote_blockers.append("مقادیر Bid/Ask نامعتبر هستند")
            age_ms = now_ms - ts
            if age_ms < 0:
                quote_blockers.append("زمان قیمت در آینده قرار دارد")
            elif age_ms > 30_000:
                quote_blockers.append("قیمت بیش از ۳۰ ثانیه قدیمی است")
            if not isinstance(quote.get("source"), str) or not quote["source"].strip():
                quote_blockers.append("منبع قیمت مشخص نیست")
            spread = round((ask-bid)/0.0001, 2) if bid > 0 and ask >= bid else None
            spread_cap = {"EURUSD": 0.8, "GBPUSD": 1.2}[symbol]
            if spread is not None and spread > spread_cap:
                quote_blockers.append(f"اسپرد {spread:.2f} پیپ از سقف {spread_cap:.1f} بیشتر است")
            quote_ok = not quote_blockers
        except (KeyError, TypeError, ValueError, OverflowError):
            quote_ok, spread = False, None
            quote_blockers.append("قیمت Bid/Ask یا زمان آن موجود/قابل‌خواندن نیست")
        sym_bars = bars_root.get(symbol) if isinstance(bars_root.get(symbol), dict) else {}
        timeframe_results = {}
        for tf in ("M5", "M15", "H1", "H4", "D1"):
            rows = sym_bars.get(tf)
            try:
                checked = validate_bars(rows, tf, now_ms)
                timeframe_results[tf] = {"ready": True, "raw": len(rows), "closed_valid": len(checked), "reason": ""}
            except (DataError, TypeError, ValueError) as exc:
                timeframe_results[tf] = {"ready": False, "raw": len(rows) if isinstance(rows, list) else 0,
                                          "closed_valid": 0, "reason": str(exc)}
        pair_news_ok, pair_news_reason, pair_news_state = news_checks[symbol]
        scalp_tfs = ("M5", "M15", "H1", "H4")
        swing_tfs = ("H1", "H4", "D1")
        common_blockers = list(quote_blockers)
        if not dxy_ok:
            common_blockers.append(dxy_reason or "زمینه DXY معتبر نیست")
        if not pair_news_ok:
            common_blockers.append(pair_news_reason or "وضعیت اخبار معتبر نیست")
        scalp_blockers = common_blockers + [
            f"{tf}: {timeframe_results[tf]['reason'] or 'کندل معتبر کافی نیست'}"
            for tf in scalp_tfs if not timeframe_results[tf]["ready"]
        ]
        swing_blockers = common_blockers + [
            f"{tf}: {timeframe_results[tf]['reason'] or 'کندل معتبر کافی نیست'}"
            for tf in swing_tfs if not timeframe_results[tf]["ready"]
        ]
        out[symbol] = {
            "quote_ready": quote_ok, "spread_pips": spread,
            "quote_blockers": quote_blockers,
            "dxy_ready": dxy_ok, "dxy_reason": dxy_reason,
            "news_ready": pair_news_ok, "news_reason": pair_news_reason,
            "news_state": pair_news_state,
            "timeframes": timeframe_results,
            "scalp_ready": not scalp_blockers, "swing_ready": not swing_blockers,
            "scalp_blockers": scalp_blockers, "swing_blockers": swing_blockers,
        }
    ready = dxy_ok and news_ok and all(v["scalp_ready"] and v["swing_ready"] for v in out.values())
    return {"ready": ready, "symbols": out,
            "context": {"dxy": dxy_ok, "news": news_ok},
            "message": "همه ورودی‌های لازم آماده‌اند." if ready else "یک یا چند ورودی لازم ناقص، قدیمی یا نامعتبر است؛ سیگنال مسدود می‌ماند."}


def _run_gated_scan(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """Run the four technical cores independently; the global candle audit is diagnostic only.

    Each core validates only the timeframes it actually needs inside run_v3.
    A missing H4/D1 series must not suppress a valid M5 scalp, and a bad
    EURUSD series must not suppress an independently valid GBPUSD setup.
    Invalid/stale quotes and candles still produce WAIT inside the engines.
    """
    now_ms = int(time.time() * 1000)
    gate = evaluate_scan_candle_gate(snapshot, now_ms=now_ms)
    v3 = run_v3(snapshot)
    timeframe_by_mode = {
        "SCALP": "M5", "SWING": "H1", "MULTI_DAY": "H4", "REVERSAL": "M15"
    }
    audit_symbols: dict[str, dict[str, Any]] = {}
    market_regimes: dict[str, Any] = {}
    predictive_brains: dict[str, Any] = {}
    market_contexts: dict[str, Any] = {}
    eight_core_by_symbol: dict[str, Any] = {}
    v3_symbols = v3.get("symbols") or {}
    for symbol in ("EURUSD", "GBPUSD"):
        analysis = v3_symbols.get(symbol) or {
            "signals": [],
            "engine_diagnostics": {
                mode: {"status": "WAIT", "reasons": [v3.get("reason") or "داده بازار هنوز دریافت نشده است."]}
                for mode in timeframe_by_mode
            },
            "market_regime": {},
            "predictive_brain": {"state": "WAIT", "reasons": [v3.get("reason") or "داده بازار هنوز دریافت نشده است."]},
            "context": {},
            "eight_core": {},
        }
        signals = analysis.get("signals") or []
        diagnostics = analysis.get("engine_diagnostics") or {}
        symbol_bars = (((snapshot or {}).get("bars") or {}).get(symbol) or {}) if isinstance(snapshot, dict) else {}
        modes: dict[str, Any] = {}
        for mode, timeframe in timeframe_by_mode.items():
            signal = next((item for item in signals if item.get("engine") == mode), None)
            diagnostic = diagnostics.get(mode) or {}
            candle_ts = (signal or {}).get("signal_candle_ts_ms")
            if not isinstance(candle_ts, int):
                rows = symbol_bars.get(timeframe) or []
                candle_ts = rows[-1].get("ts") if rows and isinstance(rows[-1], dict) else None
            modes[mode] = {
                "status": "SIGNAL" if signal else str(diagnostic.get("status") or "WAIT").upper(),
                "side": (signal or {}).get("direction", "WAIT"),
                "score": (signal or {}).get("score"),
                "entry": (signal or {}).get("entry"),
                "stop_loss": (signal or {}).get("stop_loss"),
                "take_profits": (signal or {}).get("take_profits", []),
                "signal_id": (signal or {}).get("signal_id") or (
                    f"v3:{symbol}:{mode}:{candle_ts}" if candle_ts else None
                ),
                "signal_candle_ts_ms": candle_ts,
                "reason": "؛ ".join(diagnostic.get("reasons") or []) or (
                    "ستاپ معتبر تشکیل شد." if signal else "شرایط ورود هنوز کامل نیست."
                ),
                "diagnostic_facts": diagnostic.get("facts") or {},
                "reasons": (signal or {}).get("rationale") or diagnostic.get("reasons") or [],
                "rationale": (signal or {}).get("rationale") or [],
                "fundamental_context": (signal or {}).get("fundamental_context") or {},
                "warnings": [],
                "spread_pips": (signal or {}).get("cost_pips"),
                "indicators": {},
                "score_note": (signal or {}).get("confidence_label"),
                "market_context": {
                    **((signal or {}).get("fundamental_context") or {}),
                    **((signal or {}).get("market_context") or {}),
                },
                "data_sources": {
                    "quote": ((analysis.get("context") or {}).get("price_source") or "نامشخص"),
                    "DXY": ((analysis.get("context") or {}).get("dxy_reason") or "زمینه مستقل"),
                    "news": ((analysis.get("context") or {}).get("news_state") or {}).get("source", "زمینه مستقل"),
                },
                "macro_alignment_score": (signal or {}).get("macro_alignment_score"),
                "v3_signal": signal,
            }
        audit_symbols[symbol] = modes
        market_regimes[symbol] = analysis.get("market_regime") or {}
        predictive_brains[symbol] = analysis.get("predictive_brain") or {}
        market_contexts[symbol] = analysis.get("context") or {}
        eight_core_by_symbol[symbol] = analysis.get("eight_core") or {}

    signal_count = sum(
        1 for symbol in audit_symbols.values()
        for mode, item in symbol.items()
        if mode in timeframe_by_mode and item.get("status") == "SIGNAL"
    )
    result = {
        "generated_at_ms": now_ms,
        "strategy_version": "elia-eight-core-v1",
        "status": "SIGNALS" if signal_count else "WAIT",
        "symbols": audit_symbols,
        "summary": {"signals": signal_count, "waiting": 8 - signal_count},
        "eight_core": v3.get("eight_core") or {},
        "eight_core_by_symbol": eight_core_by_symbol,
        "market_regimes": market_regimes,
        "predictive_brains": predictive_brains,
        "market_contexts": market_contexts,
        "engine_diagnostics": {
            symbol: (analysis.get("engine_diagnostics") or {})
            for symbol, analysis in (v3.get("symbols") or {}).items()
        },
        "v3_result": v3,
        "candle_integrity": gate,
        "candle_integrity_is_global_veto": False,
        "execution_enabled": False,
        "note": "هر موتور فقط با داده معتبر تایم‌فریم موردنیاز خودش ارزیابی می‌شود؛ داده نامعتبر همچنان برای همان موتور WAIT می‌سازد.",
    }
    result["swing_alerts"] = swing_risk_monitor(snapshot, result, now_ms=now_ms)
    return result


def _scan_and_store(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Run one gated analysis pass and persist its audit record; never executes orders."""
    result = _run_gated_scan(snapshot)
    recorded_at = datetime.now(timezone.utc).isoformat()
    saved = record_scan(result, recorded_at)
    with _FORECAST_CACHE_LOCK:
        predictive_slot = _FORECAST_CACHE["predictive_ai"]
        predictive_data = copy.deepcopy(predictive_slot.get("data"))
        predictive_generated_at = predictive_slot.get("generated_at_ms")
    forecast_fresh = (isinstance(predictive_generated_at, int) and
                      0 <= int(time.time() * 1000) - predictive_generated_at <= 30 * 60 * 1000)
    if isinstance(predictive_data, dict) and forecast_fresh:
        result["research_forecasts"] = {
            "predictive_ai_by_symbol": {
                symbol: {"reversal_risk_pct": item.get("reversal_risk_pct"),
                         "reversal_method": item.get("reversal_method")}
                for symbol, item in (predictive_data.get("symbols") or {}).items()
                if isinstance(item, dict)
            }
        }
    # Outcome review is per-signal/timeframe and must not be blocked by
    # unrelated global DXY/news/H4/D1 readiness gates.
    result["outcome_review"] = _review_lifecycle_safely(snapshot, result)
    daily_audit = get_daily_signal_audit()
    result["audit"] = {**saved, "strategy_version": result.get("strategy_version") or "signal-engine-v2.1", "daily_signal_audit": {"date": daily_audit["audit_date_utc"], "status": daily_audit["status"], "reviewed_signals": daily_audit["reviewed_signals"], "finding_count": daily_audit["finding_count"]}}
    with _lock:
        _state["last_scan"] = result
        _state["updated_at"] = recorded_at
        _state["last_scan_error"] = None
        _state["last_scan_error_at"] = None
    return result


def _review_lifecycle_safely(snapshot: dict[str, Any] | None,
                             scan_result: dict[str, Any] | None = None) -> dict[str, Any]:
    """Serialize lifecycle reviews shared by the signal scanner and guardian."""
    with _lifecycle_review_lock:
        return review_signal_outcomes(snapshot, scan_result)


def _shadow_forecast_summary() -> dict[str, Any]:
    with _FORECAST_CACHE_LOCK:
        cache = copy.deepcopy(_FORECAST_CACHE)
    summary = {}
    keep = (
        "state", "direction", "timeframe", "bars_used", "bars_required",
        "probability_down_pct", "probability_flat_pct", "probability_up_pct",
        "model_probability_down_pct", "model_probability_flat_pct", "model_probability_up_pct",
        "validation_accuracy_pct", "validation_baseline_pct", "confidence_pct",
        "expected_return_pct", "expected_change_pct", "uncertainty_pct_1sigma",
        "range_estimate_pct_1sigma", "model_quality_score", "regime", "median_price",
        "price_interval_80", "flat_threshold", "dxy_adjustment_per_bar",
    )
    for engine, slot in cache.items():
        data = slot.get("data") or {}
        symbols = {}
        for symbol, item in (data.get("symbols") or {}).items():
            horizons = {}
            for name, value in (item.get("horizons") or {}).items():
                horizons[name] = {key: value.get(key) for key in keep if key in value}
                recommendation = value.get("recommendation")
                if isinstance(recommendation, dict):
                    horizons[name]["recommendation"] = {
                        key: recommendation.get(key)
                        for key in ("action", "state", "reason", "confidence_pct")
                        if key in recommendation
                    }
            symbols[symbol] = {
                "state": item.get("state"),
                "reason": item.get("reason"),
                "reversal_risk_pct": item.get("reversal_risk_pct"),
                "bars_used": item.get("bars_used"),
                "bars_used_by_timeframe": item.get("bars_used_by_timeframe"),
                "dxy_context": item.get("dxy_context"),
                "news_context": item.get("news_context"),
                "horizons": horizons,
            }
        summary[engine] = {
            "cache_state": slot.get("state"),
            "generated_at_ms": slot.get("generated_at_ms"),
            "reason": slot.get("reason"),
            "symbols": symbols,
        }
    return summary


def _shadow_scan_worker(stop_event: Event) -> None:
    """Paper-only live scan loop, enabled explicitly on the isolated staging service."""
    interval = max(30, min(300, int(os.environ.get("ELIA_SHADOW_SCAN_INTERVAL_SECONDS", "60"))))
    stop_event.wait(15)  # let the quote/candle providers initialize first
    while not stop_event.is_set():
        started = time.monotonic()
        try:
            with _lock:
                snapshot = copy.deepcopy(_state.get("snapshot"))
            if not isinstance(snapshot, dict) or not snapshot.get("bars"):
                print("[ELIA_SHADOW_SCAN] snapshot_not_ready")
            else:
                result = _scan_and_store(snapshot)
                modes = result.get("symbols") or {}
                signal_details = []
                wait_reasons = {}
                for symbol, symbol_modes in modes.items():
                    wait_reasons[symbol] = {}
                    for mode, item in (symbol_modes or {}).items():
                        if item.get("status") == "SIGNAL":
                            signal_details.append({
                                "symbol": symbol, "mode": mode, "side": item.get("side"),
                                "score": item.get("score"), "entry": item.get("entry"),
                                "stop_loss": item.get("stop_loss"),
                                "take_profits": item.get("take_profits") or [],
                                "signal_id": item.get("signal_id"),
                                "macro_alignment_score": item.get("macro_alignment_score"),
                                "rationale": item.get("rationale") or item.get("reasons") or [],
                                "market_context": item.get("market_context") or item.get("fundamental_context") or {},
                            })
                        else:
                            wait_reasons[symbol][mode] = {
                                "reason": str(item.get("reason") or "شرایط ورود کامل نیست.")[:220],
                                "facts": item.get("diagnostic_facts") or item.get("facts") or {},
                            }
                bars = snapshot.get("bars") or {}
                bar_counts = {
                    symbol: {tf: len((bars.get(symbol) or {}).get(tf) or [])
                             for tf in ("M5", "M15", "H1", "H4", "D1")}
                    for symbol in ("EURUSD", "GBPUSD")
                }
                review = result.get("outcome_review") or {}
                payload = {
                    "at": datetime.now(timezone.utc).isoformat(),
                    "strategy_version": result.get("strategy_version"),
                    "signals": (result.get("summary") or {}).get("signals", 0),
                    "waiting": (result.get("summary") or {}).get("waiting", 8),
                    "bar_counts": bar_counts,
                    "signals_detail": signal_details,
                    "wait_reasons": wait_reasons,
                    "outcome_review": {
                        "reviewed": review.get("reviewed", 0),
                        "updated": review.get("updated", 0),
                        "alerts": review.get("alerts", []),
                    },
                    "forecast_models": _shadow_forecast_summary(),
                    "eight_core_summary": {
                        key: (result.get("eight_core") or {}).get(key)
                        for key in ("version", "core_count", "connected_core_count",
                                    "ready_core_count", "technical_signal_count", "macro_and_news_vote")
                    },
                    "eight_core_by_symbol": result.get("eight_core_by_symbol") or {},
                    "macro_context": {
                        "dxy": {key: (snapshot.get("dxy") or {}).get(key)
                                for key in ("status", "trend", "value", "timeframe", "source", "reason", "ts")},
                        "news": {key: (snapshot.get("news") or {}).get(key)
                                 for key in ("status", "source", "checked_at", "reason", "high_impact_count")},
                        "provider_status": {key: (snapshot.get("provider_status") or {}).get(key)
                                            for key in ("dxy", "news", "dxy_source", "complete_for_signals")},
                    },
                    "duration_ms": round((time.monotonic() - started) * 1000, 1),
                    "execution_enabled": False,
                }
                print("[ELIA_SHADOW_SCAN] " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        except Exception as exc:
            print(f"[ELIA_SHADOW_SCAN_ERROR] {type(exc).__name__}: {str(exc)[:240]}")
        stop_event.wait(interval)


def _start_shadow_scan_worker() -> str:
    """Start only when explicitly enabled on the separate staging Railway project."""
    global _shadow_scan_thread
    enabled = os.environ.get("ELIA_SHADOW_SCAN_ENABLED", "").strip().lower() in {"1", "true", "yes"}
    if not enabled:
        return "Shadow scan disabled."
    with _shadow_scan_guard:
        if _shadow_scan_thread and _shadow_scan_thread.is_alive():
            return "Shadow scan already running."
        _shadow_scan_stop.clear()
        _shadow_scan_thread = Thread(
            target=_shadow_scan_worker, args=(_shadow_scan_stop,),
            name="elia-shadow-paper-scan", daemon=True
        )
        _shadow_scan_thread.start()
    return "Isolated paper-only shadow scan started."


def _position_risk_guardian_worker(stop_event: Event) -> None:
    """Review open paper-signal lifecycles independently of unrelated market-context gates."""
    while not stop_event.wait(60):
        with _lock:
            snapshot = copy.deepcopy(_state.get("snapshot"))
            scan_result = copy.deepcopy(_state.get("last_scan") or {})
        checked_at = datetime.now(timezone.utc).isoformat()
        if not isinstance(snapshot, dict):
            with _lock:
                _state["position_risk_guardian"] = {
                    "status": "WAITING_FOR_MARKET_DATA", "checked_at": checked_at,
                    "message": "برای پایش موقعیت‌ها هنوز snapshot بازار موجود نیست.",
                    "execution_enabled": False}
            continue
        try:
            # review_signal_outcomes validates post-signal candles and fresh
            # bid/ask marks itself. Missing DXY/news must not freeze TP/SL review.
            review = _review_lifecycle_safely(snapshot, scan_result)
            reviewed = int(review.get("reviewed", 0))
            updated = int(review.get("updated", 0))
            with _lock:
                _state["position_risk_guardian"] = {
                    "status": "ACTIVE" if reviewed else "WAITING_FOR_SIGNAL_DATA",
                    "checked_at": checked_at, "reviewed": reviewed, "updated": updated,
                    "new_alerts": len(review.get("alerts", [])),
                    "last_alerts": review.get("alerts", []),
                    "message": ("پایش مستقل TP/SL و ریسک سیگنال‌ها انجام شد؛ هیچ معامله‌ای خودکار اجرا یا بسته نمی‌شود."
                                if reviewed else
                                "هنوز سیگنال بازی یا کندل بسته بعد از صدور برای ارزیابی وجود ندارد."),
                    "execution_enabled": False}
        except Exception as exc:
            with _lock:
                _state["position_risk_guardian"] = {
                    "status": "ERROR", "checked_at": checked_at,
                    "message": "خطای پایش مستقل (" + type(exc).__name__ + ")",
                    "execution_enabled": False}


def _start_position_risk_guardian() -> str:
    global _guardian_thread
    with _worker_guard:
        if _guardian_thread is not None and _guardian_thread.is_alive():
            return "پایش مستقل ریسک موقعیت‌ها از قبل فعال است."
        _guardian_stop.clear()
        _guardian_thread = Thread(target=_position_risk_guardian_worker,
                                  args=(_guardian_stop,), name="elia-position-risk-guardian",
                                  daemon=True)
        _guardian_thread.start()
    return "پایش مستقل ریسک موقعیت‌ها هر ۶۰ ثانیه فعال شد."


def _periodic_scan_worker(stop_event: Event) -> None:
    """Rescan the latest snapshot while user activation remains on.

    This loop does not fetch external data. It re-evaluates only snapshots
    delivered by a separately configured provider; stale snapshots fail closed
    inside the signal service. It exits promptly after Stop is pressed.
    """
    while not stop_event.wait(SCAN_INTERVAL_SECONDS):
        with _lock:
            if not _state["active"]:
                return
            snapshot = _state["snapshot"]
        # Revalidate cached news often enough for the five-minute local gate.
        # The provider client itself caches for three hours, protecting the small quota.
        try:
            _start_finance_calendar_refresh()
            _start_dxy_refresh()
        except Exception:
            pass  # Missing/failed context always remains unknown and blocks signals.
        if isinstance(snapshot, dict):
            try:
                _scan_and_store(snapshot)
            except Exception as exc:
                # A failed cycle must not terminate the worker or create a signal.
                # Keep a bounded, non-sensitive diagnostic for the operator UI.
                with _lock:
                    _state["last_scan_error"] = f"خطای چرخه تحلیل ({type(exc).__name__})"
                    _state["last_scan_error_at"] = datetime.now(timezone.utc).isoformat()
                    _state["last_scan_error_count"] = int(_state.get("last_scan_error_count", 0)) + 1
                continue


@app.post("/api/scan/start")
def start_scan():
    global _worker_thread
    with _lock:
        _state["active"] = True
    with _worker_guard:
        if _worker_thread is not None and _worker_thread.is_alive() and _worker_stop.is_set():
            _worker_thread.join(timeout=1.0)
        if _worker_thread is None or not _worker_thread.is_alive():
            _worker_stop.clear()
            _worker_thread = Thread(target=_periodic_scan_worker, args=(_worker_stop,),
                                    name="fx-periodic-scan", daemon=True)
            _worker_thread.start()
    provider_message = _start_tiingo_stream()
    news_message = _start_finance_calendar_refresh()
    dxy_message = _start_dxy_refresh()
    return {"active": True, "interval_seconds": SCAN_INTERVAL_SECONDS,
            "provider": provider_message, "news_provider": news_message, "dxy_provider": dxy_message,
            "message": "اسکن فعال شد؛ آخرین داده هر ۶۰ ثانیه دوباره تحلیل می‌شود. " + provider_message + " " + news_message + " " + dxy_message}

@app.post("/api/scan/stop")
def stop_scan():
    global _worker_thread
    with _lock:
        _state["active"] = False
    _worker_stop.set()
    _stop_tiingo_stream()
    with _worker_guard:
        worker = _worker_thread
    if worker and worker.is_alive() and worker is not __import__('threading').current_thread():
        worker.join(timeout=1.0)
    return {"active": False, "message": "اسکن متوقف شد. تاریخچه حفظ شده است."}

@app.get("/api/candles")
def market_candles(symbol: str = "EURUSD", timeframe: str = "M15", limit: int = 100):
    """Return only validated, closed OHLC candles from the current market snapshot.

    This endpoint is read-only. It never fabricates candles or substitutes
    another symbol/timeframe when data is missing or fails integrity checks.
    """
    symbol = symbol.upper().replace("/", "")
    timeframe = timeframe.upper()
    if symbol not in ("EURUSD", "GBPUSD"):
        raise HTTPException(status_code=400, detail="نماد پشتیبانی نمی‌شود.")
    if timeframe not in ("M5", "M15", "H1", "H4", "D1"):
        raise HTTPException(status_code=400, detail="بازه زمانی پشتیبانی نمی‌شود.")
    try:
        limit = max(20, min(int(limit), 300))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="تعداد کندل نامعتبر است.")
    with _lock:
        snapshot = _state.get("snapshot")
    if not isinstance(snapshot, dict):
        return {"symbol": symbol, "timeframe": timeframe, "candles": [],
                "source": None, "count": 0, "valid": False,
                "message": "هنوز داده بازار دریافت نشده است."}
    bars_root = snapshot.get("bars") if isinstance(snapshot.get("bars"), dict) else {}
    symbol_bars = bars_root.get(symbol) if isinstance(bars_root.get(symbol), dict) else {}
    raw = symbol_bars.get(timeframe)
    try:
        validated = validate_bars(raw, timeframe, int(time.time() * 1000))
    except (DataError, TypeError, ValueError) as exc:
        return {"symbol": symbol, "timeframe": timeframe, "candles": [],
                "source": None, "count": 0, "valid": False,
                "message": f"کندل‌ها از ممیزی سلامت عبور نکردند: {str(exc)[:180]}"}
    quote = (snapshot.get("quotes") or {}).get(symbol, {})
    source = quote.get("source") if isinstance(quote, dict) else None
    return {"symbol": symbol, "timeframe": timeframe, "candles": validated[-limit:],
            "source": source, "count": min(len(validated), limit), "valid": True,
            "last_candle_at": validated[-1]["ts"],
            "message": "فقط کندل‌های بسته و معتبر نمایش داده می‌شوند."}


@app.post("/api/market-snapshot")
def update_snapshot(body: SnapshotBody):
    """Feed adapter posts a complete, source-attributed snapshot here.

    This endpoint is intended for localhost development only until auth/TLS
    and provider-side validation are added for remote deployment.
    """
    payload = body.model_dump()
    integration_result = _integration_runtime.ingest_snapshot(payload)
    with _lock:
        _state["snapshot"] = payload
        return {"accepted": True, "integration": integration_result,
                "received_at": datetime.now(timezone.utc).isoformat(),
                "note": "داده دریافت شد؛ اعتبار کامل و تازگی آن هنگام تحلیل نیز بررسی می‌شود."}

@app.post("/api/scan/now")
def scan_now():
    with _lock:
        if not _state["active"]:
            raise HTTPException(status_code=409, detail="ابتدا اسکن را فعال کنید.")
        snapshot = _state["snapshot"]
    return _scan_and_store(snapshot)

@app.get("/api/results/latest")
def latest():
    with _lock:
        return _state["last_scan"] or {"status": "NO_SCAN", "message": "هنوز تحلیلی انجام نشده است."}

@app.get("/api/history")
def history(limit: int = 200):
    return get_signal_history(limit)

@app.post("/api/history/review")
def review_history_now():
    """Manually review all active signal outcomes against the latest closed candles."""
    with _lock:
        snapshot = _state.get("snapshot")
        scan_result = _state.get("last_scan") or {}
    if not isinstance(snapshot, dict):
        return {"reviewed": 0, "updated": 0, "alerts": [],
                "message": "داده بازار برای بررسی نتیجه سیگنال‌ها موجود نیست.",
                "execution_enabled": False}
    gate = evaluate_scan_candle_gate(snapshot, now_ms=int(time.time() * 1000))
    if not gate.get("analysis_permitted"):
        return {"reviewed": 0, "updated": 0, "alerts": [],
                "message": "کندل‌ها از ممیزی سلامت عبور نکردند؛ نتیجه سیگنال‌ها فعلاً تغییر نمی‌کند.",
                "candle_integrity": gate, "execution_enabled": False}
    return _review_lifecycle_safely(snapshot, scan_result)

@app.get("/api/position-risk/status")
def position_risk_guardian_status():
    with _lock:
        return copy.deepcopy(_state.get("position_risk_guardian") or {
            "status": "NOT_STARTED", "execution_enabled": False,
            "message": "پایش مستقل هنوز شروع نشده است."})


@app.get("/api/history/outcomes")
def history_outcomes(limit: int = 200):
    return get_signal_history(limit)

@app.get("/api/scans")
def scans(limit: int = 100):
    """Durable audit trail of every scan, including WAIT-only scans."""
    return get_scan_history(limit)

@app.get("/api/audit/daily")
def daily_signal_audit():
    """Read-only daily structural review of generated signals."""
    return get_daily_signal_audit()


@app.post("/api/ai-engine/v4/scan")
@app.post("/api/ai-engine/v3/scan")
def scan_v3_now():
    """Run the independent V3 engines; ensure quote/news/DXY workers are started first."""
    # The dashboard's direct v4 scan route must not silently analyze an empty
    # in-memory snapshot. Start the same providers used by the normal scan flow.
    # Workers are idempotent and populate the snapshot asynchronously.
    try:
        provider_start = _start_tiingo_stream()
    except Exception as exc:
        provider_start = "جریان قیمت شروع نشد: " + type(exc).__name__
    try:
        news_start = _start_finance_calendar_refresh()
    except Exception as exc:
        news_start = "تقویم خبر شروع نشد: " + type(exc).__name__
    try:
        dxy_start = _start_dxy_refresh()
    except Exception as exc:
        dxy_start = "منبع DXY شروع نشد: " + type(exc).__name__
    with _lock:
        snapshot = _state.get("snapshot")
    result = run_v3(snapshot)
    result["generated_at_ms"] = int(time.time() * 1000)
    result["provider_startup"] = {"prices": provider_start, "news": news_start, "dxy": dxy_start}
    if not isinstance(snapshot, dict):
        result["operator_diagnostic"] = "هنوز snapshot قیمت دریافت نشده است؛ جریان داده تازه راه‌اندازی شد. پس از ورود قیمت و کندل معتبر دوباره تحلیل می‌شود."
    audit_symbols = {}
    for symbol, analysis in (result.get("symbols") or {}).items():
        modes = {}
        for horizon in ("SCALP", "SWING", "MULTI_DAY", "REVERSAL"):
            signal = next((x for x in analysis.get("signals", []) if x.get("engine") == horizon), None)
            timeframe = {"SCALP": "M5", "SWING": "H1", "MULTI_DAY": "H4", "REVERSAL": "M15"}[horizon]
            symbol_bars = ((snapshot or {}).get("bars") or {}).get(symbol, {}) if isinstance(snapshot, dict) else {}
            tf_rows = symbol_bars.get(timeframe, []) if isinstance(symbol_bars, dict) else []
            candle_ts = (tf_rows[-1].get("ts") if signal and isinstance(tf_rows, list) and tf_rows and isinstance(tf_rows[-1], dict) else None)
            modes[horizon] = {
                "status": "SIGNAL" if signal else "WAIT",
                "side": (signal or {}).get("direction", "WAIT"),
                "score": (signal or {}).get("score"),
                "entry": (signal or {}).get("entry"),
                "stop_loss": (signal or {}).get("stop_loss"),
                "take_profits": (signal or {}).get("take_profits", []),
                "signal_id": f"v3:{symbol}:{horizon}:{candle_ts or (signal or {}).get('signal_id') or result.get('generated_at','')}",
                "signal_candle_ts_ms": candle_ts,
                "v3_signal": signal,
            }
        audit_symbols[symbol] = modes
    audit_payload = {
        "generated_at_ms": int(time.time() * 1000),
        "strategy_version": "signal-engine-v4.0",
        "summary": result.get("summary", {"signals": 0, "waiting": 6}),
        "symbols": audit_symbols,
        "execution_enabled": False,
        "v3_result": result,
    }
    recorded_at = datetime.now(timezone.utc).isoformat()
    saved = record_scan(audit_payload, recorded_at)
    gate = evaluate_scan_candle_gate(snapshot, now_ms=int(time.time() * 1000))
    result["outcome_review"] = (_review_lifecycle_safely(snapshot, result) if gate.get("analysis_permitted") else
                                {"reviewed": 0, "updated": 0, "alerts": [],
                                 "message": "کندل‌ها از ممیزی سلامت عبور نکردند؛ نتیجه سیگنال‌ها تغییر نکرد.",
                                 "candle_integrity": gate, "execution_enabled": False})
    result["audit"] = {**saved, "strategy_version": "signal-engine-v4.0"}
    return result

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api_server:app", host="127.0.0.1", port=8765, reload=False)
