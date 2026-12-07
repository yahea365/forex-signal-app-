import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from fastapi.testclient import TestClient
import api_server
from auth_security import issue_token, verify_token, authenticate_password, TOKEN_TTL_SECONDS
from deployment_readiness import deployment_preflight

client = TestClient(api_server.app)


def _production(monkeypatch, tmp_path):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'production')
    monkeypatch.setenv('FX_PUBLIC_BASE_URL', 'https://app.example.test')
    monkeypatch.setenv('FX_ALLOWED_HOSTS', 'app.example.test')
    monkeypatch.setenv('FX_ALLOWED_ORIGINS', 'https://app.example.test')
    monkeypatch.setenv('FX_TRUST_PROXY_TLS', 'true')
    monkeypatch.setenv('FX_AUTH_SECRET', 's' * 48)
    monkeypatch.setenv('FX_ADMIN_USERNAME', 'operator')
    monkeypatch.setenv('FX_ADMIN_PASSWORD', 'a-long-test-password-123')
    monkeypatch.setenv('FX_APP_DB_PATH', str(tmp_path / 'history.sqlite3'))


def _headers():
    return {'host': 'app.example.test', 'x-forwarded-proto': 'https',
            'origin': 'https://app.example.test'}


def test_production_protected_api_requires_bearer(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    r = client.get('/api/readiness', headers=_headers())
    assert r.status_code == 401
    assert r.headers['cache-control'] == 'no-store, max-age=0'


def test_login_issues_short_lived_signed_token_and_protected_me(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    login = client.post('/api/auth/login', headers=_headers(), json={
        'username': 'operator', 'password': 'a-long-test-password-123'})
    assert login.status_code == 200
    payload = login.json()
    assert payload['token_type'] == 'Bearer' and payload['expires_in'] == 30 * 24 * 60 * 60
    claims = verify_token(payload['access_token'])
    assert claims['sub'] == 'operator'
    me = client.get('/api/auth/me', headers={**_headers(), 'authorization': 'Bearer ' + payload['access_token']})
    assert me.status_code == 200 and me.json() == {'authenticated': True, 'username': 'operator', 'role': 'admin'}


def test_invalid_password_and_malformed_token_are_rejected(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    bad = client.post('/api/auth/login', headers=_headers(), json={
        'username': 'operator', 'password': 'wrong-password'})
    assert bad.status_code == 401
    assert verify_token('bad.token') is None


def test_expired_and_tampered_tokens_fail(monkeypatch, tmp_path):
    monkeypatch.setenv('FX_AUTH_SECRET', 's' * 48)
    monkeypatch.setenv('FX_ADMIN_USERNAME', 'operator')
    monkeypatch.setenv('FX_ADMIN_PASSWORD', 'a-long-test-password-123')
    monkeypatch.setenv('FX_APP_DB_PATH', str(tmp_path / 'sessions.sqlite3'))
    token = issue_token('operator', now=100)
    assert verify_token(token['access_token'], now=100 + TOKEN_TTL_SECONDS + 1) is None
    assert verify_token(token['access_token'] + 'x', now=101) is None


def test_production_rejects_bad_origin_host_and_plain_http(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    bad_origin = client.get('/api/readiness', headers={**_headers(), 'origin': 'https://evil.test'})
    assert bad_origin.status_code == 403
    bad_host = client.get('/api/readiness', headers={'host': 'evil.test', 'x-forwarded-proto': 'https'})
    assert bad_host.status_code == 400
    plain = client.get('/api/readiness', headers={'host': 'app.example.test', 'origin': 'https://app.example.test'})
    assert plain.status_code == 400


def test_preflight_reports_only_presence_and_never_enables_deployment(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    report = deployment_preflight()
    assert report['deployment_allowed'] is False
    assert report['secret_values_exposed'] is False
    assert report['checks']['operator_credentials_configured'] is True
    assert report['checks']['trusted_tls_proxy_declared'] is True
    assert report['status'] == 'CONFIGURED_PENDING_EXTERNAL_VERIFICATION'
    assert 'a-long-test-password-123' not in str(report)


def test_login_schema_rejects_extra_fields(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    r = client.post('/api/auth/login', headers=_headers(), json={
        'username': 'operator', 'password': 'a-long-test-password-123', 'admin': True})
    assert r.status_code == 422


def test_contract_still_has_no_execution_surface(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    body = client.get('/api/app-contract', headers=_headers()).json()
    assert body['safety']['execution_enabled'] is False
    assert body['safety']['orders_sent'] == 0
    assert 'POST /api/orders' not in str(body)


def test_production_cors_preflight_is_limited_to_allowlisted_origin(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    good = client.options('/api/readiness', headers={**_headers(),
        'access-control-request-method': 'GET', 'access-control-request-headers': 'authorization'})
    assert good.status_code == 204
    assert good.headers['access-control-allow-origin'] == 'https://app.example.test'
    assert 'Authorization' in good.headers['access-control-allow-headers']


def test_login_rate_limit_blocks_ninth_failed_attempt(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    api_server._login_attempts.clear()
    for _ in range(8):
        response = client.post('/api/auth/login', headers=_headers(), json={
            'username': 'operator', 'password': 'incorrect-password'})
        assert response.status_code == 401
    limited = client.post('/api/auth/login', headers=_headers(), json={
        'username': 'operator', 'password': 'incorrect-password'})
    assert limited.status_code == 429
    api_server._login_attempts.clear()


def test_security_headers_are_present_on_app_shell():
    response = client.get('/', headers={'host': 'localhost'})
    assert response.status_code == 200
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert response.headers['referrer-policy'] == 'strict-origin-when-cross-origin'
    assert "frame-ancestors 'none'" in response.headers['content-security-policy']


def test_minimal_container_liveness_probe_has_no_private_state():
    response = client.get('/healthz', headers={'host': 'localhost'})
    assert response.status_code == 200
    assert response.json() == {'ok': True}


def test_production_health_endpoint_is_private_but_container_liveness_is_public(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    private = client.get('/api/health', headers=_headers())
    public = client.get('/healthz', headers=_headers())
    assert private.status_code == 401
    assert public.status_code == 200


def test_logout_revokes_token_server_side(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    login = client.post('/api/auth/login', headers=_headers(), json={
        'username': 'operator', 'password': 'a-long-test-password-123'})
    token = login.json()['access_token']
    auth_headers = {**_headers(), 'authorization': 'Bearer ' + token}
    assert client.get('/api/auth/me', headers=auth_headers).status_code == 200
    logout = client.post('/api/auth/logout', headers=auth_headers)
    assert logout.status_code == 200 and logout.json()['revoked'] is True
    assert client.get('/api/auth/me', headers=auth_headers).status_code == 401


def test_login_session_is_persisted_and_survives_module_reload(monkeypatch, tmp_path):
    import importlib
    _production(monkeypatch, tmp_path)
    login = client.post('/api/auth/login', headers=_headers(), json={
        'username': 'operator', 'password': 'a-long-test-password-123'})
    token = login.json()['access_token']
    import auth_security
    importlib.reload(auth_security)
    assert auth_security.verify_token(token) is not None


def test_only_five_active_sessions_are_retained(monkeypatch, tmp_path):
    _production(monkeypatch, tmp_path)
    issued = []
    for _ in range(6):
        response = client.post('/api/auth/login', headers=_headers(), json={
            'username': 'operator', 'password': 'a-long-test-password-123'})
        assert response.status_code == 200
        issued.append(response.json()['access_token'])
    assert verify_token(issued[0]) is None
    assert all(verify_token(token) is not None for token in issued[-5:])
