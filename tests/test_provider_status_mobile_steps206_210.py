import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from fastapi.testclient import TestClient
import api_server

client = TestClient(api_server.app)


def test_provider_status_reports_missing_keys_without_secrets(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    for key in ('TIINGO_API_TOKEN', 'REALMARKETAPI_KEY', 'FC_API_KEY'):
        monkeypatch.delenv(key, raising=False)
    api_server._tiingo_stream = None
    api_server._tiingo_candles = None
    api_server._dxy_client = None
    api_server._finance_calendar_client = None
    response = client.get('/api/providers/status')
    assert response.status_code == 200
    body = response.json()
    assert body['configured_count'] == 0
    assert body['verified_or_cached_count'] == 0
    assert body['all_credentials_configured'] is False
    assert body['all_sources_verified'] is False
    assert body['credentials_exposed'] is False
    assert all(v['configured'] is False for v in body['providers'].values())
    assert 'TIINGO_API_TOKEN' not in response.text
    assert 'REALMARKETAPI_KEY' not in response.text
    assert 'FC_API_KEY' not in response.text


def test_provider_status_reports_presence_not_validity(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    monkeypatch.setenv('TIINGO_API_TOKEN', 'tiingo-test-secret')
    monkeypatch.setenv('REALMARKETAPI_KEY', 'dxy-test-secret')
    monkeypatch.setenv('FC_API_KEY', 'news-test-secret')
    api_server._tiingo_stream = None
    api_server._tiingo_candles = None
    api_server._dxy_client = None
    api_server._finance_calendar_client = None
    response = client.get('/api/providers/status')
    assert response.status_code == 200
    body = response.json()
    assert body['configured_count'] == 3
    assert body['all_credentials_configured'] is True
    assert body['all_sources_verified'] is False
    assert body['providers']['prices']['state'] == 'configured_not_connected'
    assert body['providers']['dxy']['state'] == 'configured_not_verified'
    assert body['providers']['news']['state'] == 'configured_not_verified'
    for secret in ('tiingo-test-secret', 'dxy-test-secret', 'news-test-secret'):
        assert secret not in response.text


def test_provider_status_is_protected_in_production(monkeypatch, tmp_path):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'production')
    monkeypatch.setenv('FX_ALLOWED_HOSTS', 'app.example.test')
    monkeypatch.setenv('FX_ALLOWED_ORIGINS', 'https://app.example.test')
    monkeypatch.setenv('FX_TRUST_PROXY_TLS', 'true')
    monkeypatch.setenv('FX_APP_DB_PATH', str(tmp_path / 'sessions.sqlite3'))
    response = client.get('/api/providers/status', headers={
        'host': 'app.example.test', 'origin': 'https://app.example.test', 'x-forwarded-proto': 'https'})
    assert response.status_code == 401
