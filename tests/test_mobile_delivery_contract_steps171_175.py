import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from fastapi.testclient import TestClient
import api_server
from product_contract import get_app_contract
from deployment_readiness import deployment_preflight

client = TestClient(api_server.app)


def test_mobile_contract_is_versioned_and_never_exposes_execution():
    payload = client.get('/api/app-contract')
    assert payload.status_code == 200
    body = payload.json()
    assert body['contract_version'] == '1.7.0'
    assert body['read_endpoints']['provider_status'] == 'GET /api/providers/status'
    assert body['symbols'] == ['EURUSD', 'GBPUSD']
    assert body['analysis_modes'] == {'SCALP': ['M5', 'M15'], 'SWING': ['H1', 'H4', 'D1']}
    assert body['safety']['execution_enabled'] is False
    assert body['safety']['orders_sent'] == 0
    assert body['safety']['broker_credentials_required'] is False
    assert 'POST /api/orders' not in str(body)


def test_contract_returns_defensive_copy():
    first = get_app_contract()
    first['symbols'].append('BTCUSD')
    assert 'BTCUSD' not in get_app_contract()['symbols']


def test_api_responses_are_not_cacheable():
    response = client.get('/api/health')
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store, max-age=0'
    assert response.headers['pragma'] == 'no-cache'


def test_local_deployment_preflight_is_local_only(monkeypatch):
    monkeypatch.delenv('FX_DEPLOYMENT_MODE', raising=False)
    body = deployment_preflight()
    assert body['status'] == 'LOCAL_ONLY'
    assert body['deployment_allowed'] is False
    assert body['checks']['localhost_api_guard_active'] is True
    assert body['secret_values_exposed'] is False


def test_production_preflight_stays_blocked_even_when_env_is_filled(monkeypatch, tmp_path):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'production')
    monkeypatch.setenv('FX_PUBLIC_BASE_URL', 'https://example.invalid')
    monkeypatch.setenv('FX_AUTH_SECRET', 'x' * 40)
    monkeypatch.setenv('FX_ALLOWED_ORIGINS', 'https://app.example.invalid')
    monkeypatch.setenv('FX_APP_DB_PATH', str(tmp_path / 'persistent.sqlite3'))
    body = deployment_preflight()
    assert body['status'] == 'BLOCKED'
    assert body['deployment_allowed'] is False
    assert 'operator_credentials_configured' in body['blockers']
    assert 'host_allowlist_configured' in body['blockers']
    assert body['secret_values_exposed'] is False


def test_invalid_deployment_mode_is_blocked(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'internet')
    body = deployment_preflight()
    assert body['status'] == 'BLOCKED'
    assert 'valid_deployment_mode' in body['blockers']
