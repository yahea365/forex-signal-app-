import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from fastapi.testclient import TestClient
import api_server

client = TestClient(api_server.app)


def _reset_state():
    api_server._worker_stop.set()
    worker = api_server._worker_thread
    if worker and worker.is_alive():
        worker.join(timeout=1.0)
    with api_server._lock:
        api_server._state.update({
            'active': False, 'snapshot': None, 'last_scan': None,
            'history': [], 'updated_at': None, 'last_scan_error': None,
            'last_scan_error_at': None, 'last_scan_error_count': 0,
        })


def test_scan_status_endpoint_reports_stopped_idle_state(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    _reset_state()
    response = client.get('/api/scan/status')
    assert response.status_code == 200
    body = response.json()
    assert body['active'] is False
    assert body['has_market_snapshot'] is False
    assert body['execution_enabled'] is False
    assert body['interval_seconds'] == api_server.SCAN_INTERVAL_SECONDS
    assert body['last_error'] is None


def test_scan_status_and_health_expose_bounded_worker_error(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    _reset_state()
    with api_server._lock:
        api_server._state.update({
            'active': True,
            'last_scan_error': 'خطای چرخه تحلیل (ValueError)',
            'last_scan_error_at': '2026-12-05T00:00:00+00:00',
            'last_scan_error_count': 3,
        })
    status = client.get('/api/scan/status').json()
    health = client.get('/api/health').json()
    assert status['active'] is True
    assert status['last_error'] == 'خطای چرخه تحلیل (ValueError)'
    assert status['error_count'] == 3
    assert health['last_scan_error_count'] == 3
    assert health['execution_enabled'] is False


def test_worker_records_error_without_terminating_or_leaking_exception_text(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    _reset_state()
    with api_server._lock:
        api_server._state.update({'active': True, 'snapshot': {'quotes': {}}})
    monkeypatch.setattr(api_server, '_start_finance_calendar_refresh', lambda: 'disabled')
    monkeypatch.setattr(api_server, '_start_dxy_refresh', lambda: 'disabled')

    def explode(_snapshot):
        raise ValueError('secret provider token must not be exposed')

    monkeypatch.setattr(api_server, '_scan_and_store', explode)

    class OneCycle:
        def __init__(self):
            self.calls = 0

        def wait(self, _seconds):
            self.calls += 1
            return self.calls > 1

        def set(self):
            return None

    api_server._periodic_scan_worker(OneCycle())
    with api_server._lock:
        assert api_server._state['last_scan_error_count'] == 1
        assert api_server._state['last_scan_error'] == 'خطای چرخه تحلیل (ValueError)'
        assert 'secret provider token' not in api_server._state['last_scan_error']


def test_scan_start_now_stop_lifecycle_persists_wait_cycle(monkeypatch, tmp_path):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    monkeypatch.setenv('FX_APP_DB_PATH', str(tmp_path / 'scan-history.sqlite3'))
    monkeypatch.setattr(api_server, 'SCAN_INTERVAL_SECONDS', 120)
    monkeypatch.setattr(api_server, '_start_tiingo_stream', lambda: 'test stream disabled')
    monkeypatch.setattr(api_server, '_start_finance_calendar_refresh', lambda: 'test news disabled')
    monkeypatch.setattr(api_server, '_start_dxy_refresh', lambda: 'test dxy disabled')
    monkeypatch.setattr(api_server, '_stop_tiingo_stream', lambda: None)
    _reset_state()

    with api_server._lock:
        api_server._state.update({'last_scan_error': 'خطای چرخه تحلیل (ValueError)',
                                  'last_scan_error_at': '2026-12-05T00:00:00+00:00'})
    started = client.post('/api/scan/start')
    assert started.status_code == 200 and started.json()['active'] is True
    result = client.post('/api/scan/now')
    assert result.status_code == 200
    assert result.json()['summary']['waiting'] == 4
    assert result.json()['execution_enabled'] is False
    status_active = client.get('/api/scan/status').json()
    assert status_active['active'] is True
    assert status_active['has_market_snapshot'] is False
    assert status_active['last_error'] is None

    stopped = client.post('/api/scan/stop')
    assert stopped.status_code == 200 and stopped.json()['active'] is False
    assert client.get('/api/scan/status').json()['active'] is False
    history = client.get('/api/scans?limit=5').json()
    assert history['count'] == 1
    assert history['items'][0]['waiting'] == 4
    _reset_state()


def test_contract_and_pwa_document_scan_lifecycle_reliability(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    contract = client.get('/api/app-contract').json()
    assert contract['contract_version'] == '1.8.0'
    assert contract['read_endpoints']['scan_status'] == 'GET /api/scan/status'
    assert contract['scan_lifecycle']['failed_cycle_creates_no_signal'] is True
    html = (ROOT / 'app' / 'static' / 'index.html').read_text(encoding='utf-8')
    assert "AbortController()" in html
    assert "if(refreshInFlight||document.hidden)return" in html
    assert "historyLoadedAt=Date.now()" in html
    assert "api('/api/scan/status')" in html
    assert "document.addEventListener('visibilitychange'" in html
