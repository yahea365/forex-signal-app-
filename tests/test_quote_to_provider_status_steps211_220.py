import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from fastapi.testclient import TestClient
import api_server

client = TestClient(api_server.app)


def setup_function():
    api_server._worker_stop.set()
    worker = api_server._worker_thread
    if worker and worker.is_alive():
        worker.join(timeout=1.0)
    api_server._state.update({
        'active': False, 'snapshot': None, 'last_scan': None,
        'history': [], 'updated_at': None,
    })
    api_server._tiingo_stream = None
    api_server._tiingo_candles = None


def _quote(bid, ask, ts, source='TEST_FEED'):
    return {'bid': bid, 'ask': ask, 'ts': ts, 'source': source}


def test_provider_status_separates_stream_configuration_from_usable_quotes(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    monkeypatch.delenv('TIINGO_API_TOKEN', raising=False)
    now = int(time.time() * 1000)
    ingest = client.post('/api/market-snapshot', json={
        'quotes': {
            'EURUSD': _quote(1.08000, 1.08005, now),
            'GBPUSD': _quote(1.27000, 1.27008, now),
        },
        'dxy': {}, 'news': {}, 'bars': {},
    })
    assert ingest.status_code == 200 and ingest.json()['accepted'] is True
    body = client.get('/api/providers/status').json()
    assert body['providers']['prices']['configured'] is False
    assert body['providers']['prices']['state'] == 'missing_configuration'
    assert body['quote_data']['state'] == 'both_pairs_fresh'
    assert body['quote_data']['fresh_symbols'] == ['EURUSD', 'GBPUSD']
    assert body['all_sources_verified'] is False


def test_provider_status_marks_partial_pair_quote_coverage(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    now = int(time.time() * 1000)
    api_server._state['snapshot'] = {'quotes': {
        'EURUSD': _quote(1.08000, 1.08005, now),
        'GBPUSD': _quote(1.27000, 1.27020, now),  # above the 1.2 pip cap
    }}
    body = client.get('/api/providers/status').json()
    assert body['quote_data']['state'] == 'one_pair_fresh'
    assert body['quote_data']['symbols']['EURUSD']['fresh_and_valid'] is True
    assert body['quote_data']['symbols']['GBPUSD']['fresh_and_valid'] is False


def test_provider_status_rejects_stale_future_and_unattributed_quotes(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    now = int(time.time() * 1000)
    api_server._state['snapshot'] = {'quotes': {
        'EURUSD': _quote(1.08000, 1.08005, now - 31_000),
        'GBPUSD': _quote(1.27000, 1.27005, now + 5_000, ''),
    }}
    body = client.get('/api/providers/status').json()
    assert body['quote_data']['state'] == 'no_fresh_quotes'
    assert body['quote_data']['symbols']['EURUSD']['fresh_and_valid'] is False
    assert body['quote_data']['symbols']['GBPUSD']['fresh_and_valid'] is False


def test_quote_quality_status_does_not_expose_provider_credentials(monkeypatch):
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    monkeypatch.setenv('TIINGO_API_TOKEN', 'never-return-this-token')
    api_server._state['snapshot'] = {'quotes': {}}
    response = client.get('/api/providers/status')
    assert response.status_code == 200
    assert 'never-return-this-token' not in response.text
    assert response.json()['credentials_exposed'] is False
    assert response.json()['quote_data']['state'] == 'no_fresh_quotes'


def test_contract_documents_quote_freshness_and_spread_policy():
    body = client.get('/api/app-contract').json()
    assert body['contract_version'] == '1.7.0'
    assert body['market_data_quality'] == {
        'quote_freshness_max_age_ms': 30000,
        'spread_caps_pips': {'EURUSD': 0.8, 'GBPUSD': 1.2},
        'quote_requires_source_attribution': True,
        'provider_transport_and_quote_usability_reported_separately': True,
        'readiness_includes_mode_specific_blockers': True,
    }
    assert body['safety']['execution_enabled'] is False
