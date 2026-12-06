from fastapi.testclient import TestClient
from app.api_server import app

client = TestClient(app)

def test_control_plane_endpoint_is_read_only_and_fail_closed():
    response = client.get('/api/provider/control-plane/status')
    assert response.status_code == 200
    body = response.json()
    assert body['status'] == 'WAIT'
    assert body['network_calls_performed'] == 0
    assert body['execution_enabled'] is False
    assert body['deployment_allowed'] is False
    assert body['orders_sent'] == 0
    assert body['secret_inventory']['values_exposed'] is False

def test_control_plane_endpoint_has_all_expected_providers():
    body = client.get('/api/provider/control-plane/status').json()
    assert set(body['providers']) == {'tiingo', 'dxy', 'news'}
    assert all(v['authenticated'] is False for v in body['providers'].values())
