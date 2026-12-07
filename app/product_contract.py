"""Versioned, read-only contract for the mobile FX analyst client.

This describes supported app capabilities; it does not expose provider secrets,
market snapshots, or any order/execution interface.
"""
from __future__ import annotations

CONTRACT_VERSION = "1.8.0"
PRODUCT_MODE = "analysis_and_alerts_only"

APP_CONTRACT = {
    "contract_version": CONTRACT_VERSION,
    "product_mode": PRODUCT_MODE,
    "symbols": ["EURUSD", "GBPUSD"],
    "analysis_modes": {
        "SCALP": ["M5", "M15"],
        "SWING": ["H1", "H4", "D1"],
    },
    "user_controls": {"scan_start": "POST /api/scan/start", "scan_stop": "POST /api/scan/stop"},
    "authentication": {"method": "short_lived_bearer_token", "login": "POST /api/auth/login",
                      "identity": "GET /api/auth/me", "logout": "POST /api/auth/logout",
                      "registration": "POST /api/auth/register", "change_username": "POST /api/auth/change-username",
                      "change_password": "POST /api/auth/change-password", "admin_user_management": "GET /api/admin/users", "admin_password_reset": "PUT /api/admin/users/{username}/password",
                      "server_side_revocation": True, "max_active_sessions_per_account": 5,
                      "token_ttl_seconds": 1800,
                      "public_registration": True, "roles": ["admin", "user"], "password_hash": "PBKDF2-HMAC-SHA256",
                      "password_min_length": 12, "required_in_production": True},
    "read_endpoints": {
        "health": "GET /api/health",
        "scan_status": "GET /api/scan/status",
        "market_status": "GET /api/market-status",
        "provider_status": "GET /api/providers/status",
        "readiness": "GET /api/readiness",
        "release_readiness": "GET /api/release/readiness",
        "storage_status": "GET /api/operations/storage-status",
        "admin_users": "GET /api/admin/users",
        "latest_result": "GET /api/results/latest",
        "signal_history": "GET /api/history",
        "scan_history": "GET /api/scans",
    },
    "market_data_quality": {
        "quote_freshness_max_age_ms": 30000,
        "spread_caps_pips": {"EURUSD": 0.8, "GBPUSD": 1.2},
        "quote_requires_source_attribution": True,
        "provider_transport_and_quote_usability_reported_separately": True,
        "readiness_includes_mode_specific_blockers": True,
    },
    "scan_lifecycle": {
        "status_endpoint": "GET /api/scan/status",
        "worker_diagnostics": True,
        "bounded_error_details": True,
        "failed_cycle_creates_no_signal": True,
    },
    "safety": {
        "execution_enabled": False,
        "orders_sent": 0,
        "broker_credentials_required": False,
        "missing_or_stale_data_result": "WAIT",
        "strategy_status": "RESEARCH_HOLD",
    },
    "release_gate": {"diagnostic_only": True, "deployment_permission_granted": False,
                     "external_staging_and_device_verification_required": True},
    "mobile_delivery": {
        "current_shell": "PWA",
        "requires_https_for_installable_remote_use": True,
        "background_push_available": False,
        "native_apk_built": False,
        "install_prompt_supported": True,
        "user_confirmed_update_available": True,
        "raster_icons": ["192x192", "512x512"],
    },
}


def get_app_contract() -> dict:
    """Return a defensive copy so callers cannot mutate the module contract."""
    import copy
    return copy.deepcopy(APP_CONTRACT)
