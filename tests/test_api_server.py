import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from fastapi.testclient import TestClient
import api_server

client = TestClient(api_server.app)

def setup_function():
    api_server._worker_stop.set()
    worker = api_server._worker_thread
    if worker and worker.is_alive():
        worker.join(timeout=1.0)
    api_server._state.update({"active": False, "snapshot": None, "last_scan": None, "history": [], "updated_at": None})

def test_health_never_enables_execution():
    r=client.get('/api/health')
    assert r.status_code == 200 and r.json()['execution_enabled'] is False

def test_scan_requires_user_activation():
    r=client.post('/api/scan/now')
    assert r.status_code == 409

def test_user_can_start_and_stop():
    assert client.post('/api/scan/start').json()['active'] is True
    assert client.post('/api/scan/stop').json()['active'] is False

def test_no_feed_fails_closed_for_all_eight_technical_evaluations():
    client.post('/api/scan/start')
    r=client.post('/api/scan/now')
    assert r.status_code == 200
    j=r.json()
    assert j['execution_enabled'] is False
    assert j['summary'] == {'signals': 0, 'waiting': 8}
    for symbol in ('EURUSD','GBPUSD'):
        for mode in ('SCALP','SWING','MULTI_DAY','REVERSAL'):
            assert j['symbols'][symbol][mode]['status'] == 'WAIT'

def test_snapshot_validation_shape():
    client.post('/api/scan/start')
    r=client.post('/api/market-snapshot', json={'quotes':{},'dxy':{},'news':{},'bars':{}})
    assert r.status_code == 200
    assert r.json()['accepted'] is True

def test_manifest_and_root_scoped_service_worker_are_available():
    m=client.get('/manifest.webmanifest')
    assert m.status_code == 200 and m.json()['start_url'] == '/'
    sw=client.get('/sw.js')
    assert sw.status_code == 200
    assert sw.headers.get('service-worker-allowed') == '/'

def test_scan_audit_is_persistent_and_records_wait_only_runs():
    client.post('/api/scan/start')
    result=client.post('/api/scan/now').json()
    assert result['audit']['scan_saved'] == 1
    assert result['audit']['new_signal_events'] == 0
    scans=client.get('/api/scans').json()
    assert scans['count'] >= 1
    assert scans['items'][0]['waiting'] == 8
    assert client.get('/api/history').json()['count'] == 0

def test_market_status_explains_missing_provider():
    r=client.get('/api/market-status')
    assert r.status_code == 200
    assert r.json()['connected'] is False
    assert 'M5' in r.json()['message']

def test_readiness_without_quote_feed_explains_missing_inputs():
    # The TestClient startup hook may already have populated DXY-only context
    # asynchronously. Regardless, no quote/candle feed must never be reported ready.
    r = client.get('/api/readiness')
    assert r.status_code == 200
    j = r.json()
    assert j['ready'] is False
    assert j['context']['news'] is False
    for symbol in ('EURUSD', 'GBPUSD'):
        if symbol in j['symbols']:
            assert j['symbols'][symbol]['quote_ready'] is False
            assert j['symbols'][symbol]['scalp_ready'] is False
            assert j['symbols'][symbol]['swing_ready'] is False


def test_readiness_does_not_call_empty_snapshot_ready():
    client.post('/api/market-snapshot', json={'quotes': {}, 'dxy': {}, 'news': {}, 'bars': {}})
    j = client.get('/api/readiness').json()
    assert j['ready'] is False
    assert j['context'] == {'dxy': False, 'news': False}
    for symbol in ('EURUSD', 'GBPUSD'):
        assert j['symbols'][symbol]['quote_ready'] is False
        assert j['symbols'][symbol]['scalp_ready'] is False
        assert j['symbols'][symbol]['swing_ready'] is False
        assert j['symbols'][symbol]['timeframes']['M5']['ready'] is False
        assert j['symbols'][symbol]['timeframes']['D1']['ready'] is False

def test_periodic_scan_runs_only_after_user_activation(monkeypatch):
    import time
    calls = []
    monkeypatch.setattr(api_server, 'SCAN_INTERVAL_SECONDS', 0.02)
    monkeypatch.setattr(api_server, 'run_scan', lambda snapshot: {
        'generated_at_ms': int(time.time() * 1000), 'execution_enabled': False,
        'symbols': {}, 'summary': {'signals': 0, 'waiting': 4}})
    monkeypatch.setattr(api_server, 'record_scan', lambda result, recorded_at: calls.append(result) or {
        'scan_saved': 1, 'new_signal_events': 0})
    news_refresh_calls = []
    monkeypatch.setattr(api_server, '_start_finance_calendar_refresh', lambda: news_refresh_calls.append(True) or 'mocked')
    client.post('/api/market-snapshot', json={'quotes': {}, 'dxy': {}, 'news': {}, 'bars': {}})
    # No worker cycle may be counted until the user activates scanning.
    assert calls == []
    client.post('/api/scan/start')
    deadline = time.time() + 1
    while not calls and time.time() < deadline:
        time.sleep(0.01)
    client.post('/api/scan/stop')
    assert calls, 'periodic worker did not run after activation'
    assert news_refresh_calls, 'periodic worker did not revalidate the news context'
    assert all(item['execution_enabled'] is False for item in calls)
    count_after_stop = len(calls)
    time.sleep(0.06)
    assert len(calls) == count_after_stop

def test_readiness_uses_strict_dxy_and_calendar_contract():
    import time
    now = int(time.time() * 1000)
    api_server._state["snapshot"] = {
        "quotes": {},
        "dxy": {"trend":"NEUTRAL", "value":104.2, "timeframe":"H1",
                "method":"EMA20/EMA50 on closed H1 bars", "ts":now-1000, "source":"TEST_DXY"},
        "news": {"status":"clear", "source":"TEST_CALENDAR", "checked_at":now-1000,
                 "coverage_complete":True, "truncated":False,
                 "coverage_start_ms":now-20*60_000, "coverage_end_ms":now+8*60*60_000,
                 "events":[]},
        "bars": {},
    }
    j = client.get('/api/readiness').json()
    assert j['context'] == {'dxy': True, 'news': True}
    assert j['symbols']['EURUSD']['news_ready'] is True
    assert j['symbols']['GBPUSD']['news_ready'] is True


def test_readiness_keeps_pair_news_ready_during_high_impact_caution():
    import time
    now = int(time.time() * 1000)
    api_server._state["snapshot"] = {
        "quotes": {},
        "dxy": {"trend":"NEUTRAL", "value":104.2, "timeframe":"H1",
                "method":"EMA20/EMA50 on closed H1 bars", "ts":now-1000, "source":"TEST_DXY"},
        "news": {"status":"clear", "source":"TEST_CALENDAR", "checked_at":now-1000,
                 "coverage_complete":True, "truncated":False,
                 "coverage_start_ms":now-20*60_000, "coverage_end_ms":now+8*60*60_000,
                 "events":[{"currency":"USD", "impact":"high", "event_at_ms":now+10*60_000,
                             "name":"US CPI"}]},
        "bars": {},
    }
    j = client.get('/api/readiness').json()
    assert j['symbols']['EURUSD']['news_ready'] is True
    assert j['symbols']['GBPUSD']['news_ready'] is True
    assert j['symbols']['EURUSD']['news_state']['status'] == 'caution'
    assert 'قفل زمانی ندارد' in j['symbols']['EURUSD']['news_reason']

def test_news_provider_status_does_not_claim_connection_without_key(monkeypatch):
    monkeypatch.delenv('FC_API_KEY', raising=False)
    api_server._finance_calendar_client = None
    r = client.get('/api/provider/news/status')
    assert r.status_code == 200
    j = r.json()
    assert j['configured'] is False
    assert j['status'] == 'missing_api_key'
    assert j['api_key_exposed'] is False


def test_finance_calendar_refresh_merges_pair_events_without_inventing_dxy(monkeypatch):
    now = int(time.time() * 1000)

    class FakeNewsClient:
        def fetch(self, pair, now_ms=None):
            currency = 'EUR' if pair == 'EURUSD' else 'GBP'
            return {
                'status': 'clear', 'source': 'Finance Calendar', 'checked_at': now,
                'coverage_complete': True, 'truncated': False,
                'coverage_start_ms': now - 20 * 60_000, 'coverage_end_ms': now + 8 * 60 * 60_000,
                'events': [{'currency': currency, 'impact': 'low', 'event_at_ms': now + 90 * 60_000,
                            'provider_event_id': pair, 'name': pair}],
            }

    monkeypatch.setattr(api_server, '_get_finance_calendar_client', lambda: FakeNewsClient())
    api_server._state['snapshot'] = {'quotes': {}, 'dxy': {'trend': 'UNKNOWN'}, 'bars': {}}
    api_server._refresh_finance_calendar()
    news = api_server._state['snapshot']['news']
    assert news['status'] == 'clear'
    assert {event['currency'] for event in news['events']} == {'EUR', 'GBP'}
    assert api_server._state['snapshot']['dxy'] == {'trend': 'UNKNOWN'}


def test_finance_calendar_refresh_fails_closed_if_one_pair_is_incomplete(monkeypatch):
    class FakeNewsClient:
        def fetch(self, pair, now_ms=None):
            return {'status': 'clear' if pair == 'EURUSD' else 'unknown',
                    'coverage_complete': pair == 'EURUSD', 'truncated': pair != 'EURUSD',
                    'events': [], 'source': 'Finance Calendar'}

    monkeypatch.setattr(api_server, '_get_finance_calendar_client', lambda: FakeNewsClient())
    api_server._state['snapshot'] = {'quotes': {}, 'dxy': {}, 'bars': {}}
    api_server._refresh_finance_calendar()
    assert api_server._state['snapshot']['news']['status'] == 'unknown'
    assert api_server._state['snapshot']['news']['coverage_complete'] is False


def test_dxy_provider_status_does_not_claim_connection_without_key(monkeypatch):
    monkeypatch.delenv('REALMARKETAPI_KEY', raising=False)
    api_server._dxy_client = None
    r = client.get('/api/provider/dxy/status')
    assert r.status_code == 200
    body = r.json()
    assert body['configured'] is False
    assert body['status'] == 'missing_api_key'
    assert body['api_key_exposed'] is False


def test_dxy_refresh_merges_only_valid_provider_context(monkeypatch):
    now = int(time.time() * 1000)
    class FakeDxyClient:
        def fetch(self, now_ms=None):
            return {'status': 'valid', 'trend': 'BUY', 'value': 104.5, 'timeframe': 'H1',
                    'method': 'EMA9/EMA21 test', 'ts': now, 'source': 'RealMarketAPI:DXY'}
    monkeypatch.setattr(api_server, '_get_dxy_client', lambda: FakeDxyClient())
    api_server._state['snapshot'] = {'quotes': {}, 'news': {'status': 'unknown'}, 'bars': {},
                                     'dxy': {'status': 'unknown'}}
    api_server._refresh_dxy()
    dxy = api_server._state['snapshot']['dxy']
    assert dxy['status'] == 'valid'
    assert dxy['source'] == 'RealMarketAPI:DXY'
    assert api_server._state['snapshot']['provider_status']['dxy'] == 'received'


def test_tiingo_candle_merge_preserves_independent_dxy_status():
    api_server._state['snapshot'] = {
        'quotes': {}, 'dxy': {'status': 'valid', 'trend': 'NEUTRAL'},
        'news': {'status': 'unknown'},
        'provider_status': {'dxy': 'received', 'news': 'unverified'},
    }
    api_server._accept_tiingo_candles({'EURUSD': {'M5': []}})
    status = api_server._state['snapshot']['provider_status']
    assert status['dxy'] == 'received'
    assert status['news'] == 'unverified'


def test_market_status_exposes_dxy_level_and_provenance_for_mobile_ui():
    now = int(time.time() * 1000)
    api_server._state['snapshot'] = {
        'quotes': {}, 'bars': {}, 'news': {'status': 'unknown'},
        'dxy': {'status': 'valid', 'trend': 'BUY', 'value': 104.25, 'source': 'RealMarketAPI:DXY',
                'ts': now - 2_000, 'timeframe': 'H1', 'method': 'EMA9/EMA21',
                'reason': 'تاریخچه بسته H1 معتبر است'},
    }
    response = client.get('/api/market-status')
    assert response.status_code == 200
    dxy = response.json()['dxy']
    assert dxy['value'] == 104.25
    assert dxy['source'] == 'RealMarketAPI:DXY'
    assert dxy['timeframe'] == 'H1'
    assert dxy['method'] == 'EMA9/EMA21'
    assert dxy['reason'] == 'تاریخچه بسته H1 معتبر است'
    assert 0 <= dxy['age_ms'] < 10_000


def test_api_rejects_non_loopback_clients_even_if_server_is_misbound():
    from fastapi.testclient import TestClient
    remote_client = TestClient(api_server.app, client=("192.0.2.25", 54321))
    response = remote_client.post('/api/market-snapshot', json={
        'quotes': {}, 'dxy': {}, 'news': {}, 'bars': {}
    })
    assert response.status_code == 403
    assert response.json()['detail'].startswith('این API فقط')


def test_api_rejects_untrusted_host_header_to_reduce_dns_rebinding_risk():
    from fastapi.testclient import TestClient
    local_client = TestClient(api_server.app, base_url='http://attacker.example',
                              client=('127.0.0.1', 54321))
    response = local_client.get('/api/health')
    assert response.status_code == 400
    assert 'نام میزبان مجاز نیست' in response.json()['detail']


def test_localhost_api_still_accepts_snapshot():
    response = client.post('/api/market-snapshot', json={
        'quotes': {}, 'dxy': {}, 'news': {}, 'bars': {}
    })
    assert response.status_code == 200
    assert response.json()['accepted'] is True


def test_market_snapshot_rejects_oversized_declared_body():
    r = client.post(
        "/api/market-snapshot",
        content=b"{}",
        headers={"content-type": "application/json", "content-length": str(api_server.MAX_MARKET_SNAPSHOT_BYTES + 1)},
    )
    assert r.status_code == 413


def test_market_snapshot_rejects_malformed_content_length():
    r = client.post(
        "/api/market-snapshot",
        content=b"{}",
        headers={"content-type": "application/json", "content-length": "not-a-number"},
    )
    assert r.status_code == 400


def test_market_snapshot_rejects_unexpected_top_level_fields():
    r = client.post(
        "/api/market-snapshot",
        json={"quotes": {}, "dxy": {}, "news": {}, "bars": {}, "execute_order": True},
    )
    assert r.status_code == 422


def test_candles_endpoint_returns_only_valid_closed_ohlc():
    now = int(time.time() * 1000)
    interval = 5 * 60_000
    start = now - 40 * interval
    rows = []
    for i in range(65):
        base = 1.0800 + i * 0.00001
        rows.append({
            'ts': start + i * interval,
            'open': base, 'high': base + 0.0003,
            'low': base - 0.0002, 'close': base + 0.0001,
            'complete': True,
        })
    # Keep the last candle closed and within the strict freshness window.
    rows[-1]['ts'] = (now // interval) * interval - interval
    for i in range(len(rows)-2, -1, -1):
        rows[i]['ts'] = rows[i+1]['ts'] - interval
    api_server._state['snapshot'] = {
        'quotes': {'EURUSD': {'source': 'TEST_FEED'}},
        'dxy': {}, 'news': {}, 'bars': {'EURUSD': {'M5': rows}},
    }
    response = client.get('/api/candles?symbol=EURUSD&timeframe=M5&limit=25')
    assert response.status_code == 200
    payload = response.json()
    assert payload['valid'] is True
    assert payload['count'] == 25
    assert payload['source'] == 'TEST_FEED'
    assert all(c['high'] >= max(c['open'], c['close'], c['low']) for c in payload['candles'])


def test_candles_endpoint_fails_closed_when_snapshot_is_missing():
    api_server._state['snapshot'] = None
    response = client.get('/api/candles?symbol=GBPUSD&timeframe=M15')
    assert response.status_code == 200
    assert response.json()['valid'] is False
    assert response.json()['candles'] == []


def test_candles_endpoint_rejects_unsupported_symbol_or_timeframe():
    assert client.get('/api/candles?symbol=USDJPY&timeframe=M5').status_code == 400
    assert client.get('/api/candles?symbol=EURUSD&timeframe=M30').status_code == 400



def test_main_scan_uses_independent_eight_core_even_when_global_audit_waits(monkeypatch):
    import api_server

    seen = []
    monkeypatch.setattr(api_server, "evaluate_scan_candle_gate", lambda snapshot, now_ms: {
        "status": "WAIT", "analysis_permitted": False,
        "reason": "one unrelated timeframe is incomplete",
    })
    monkeypatch.setattr(api_server, "run_v3", lambda snapshot: {
        "status": "SIGNALS",
        "summary": {"signals": 1, "waiting": 7},
        "eight_core": {"core_count": 8, "connected_core_count": 8},
        "symbols": {
            "EURUSD": {
                "signals": [{"engine": "SCALP", "direction": "BUY", "entry": 1.1,
                             "stop_loss": 1.099, "take_profits": [1.102],
                             "signal_id": "EURUSD:SCALP:BUY:123",
                             "signal_candle_ts_ms": 123}],
                "engine_diagnostics": {"SWING": {"status": "WAIT", "reasons": ["H4 incomplete"]}},
                "market_regime": {"M5": {"state": "TREND_UP"}},
                "predictive_brain": {"state": "WAIT"},
                "context": {},
                "eight_core": {"core_count": 8},
            },
            "GBPUSD": {"signals": [], "engine_diagnostics": {}, "market_regime": {},
                       "predictive_brain": {}, "context": {}, "eight_core": {}},
        },
    })
    monkeypatch.setattr(api_server, "swing_risk_monitor", lambda snapshot, result, now_ms: [])
    result = api_server._run_gated_scan({"bars": {}})
    seen.append(result)

    assert result["summary"] == {"signals": 1, "waiting": 7}
    assert result["symbols"]["EURUSD"]["SCALP"]["status"] == "SIGNAL"
    assert result["symbols"]["EURUSD"]["SCALP"]["signal_id"] == "EURUSD:SCALP:BUY:123"
    assert result["symbols"]["EURUSD"]["SWING"]["status"] == "WAIT"
    assert result["symbols"]["EURUSD"]["SWING"]["reason"] == "H4 incomplete"
    assert result["candle_integrity"]["analysis_permitted"] is False
    assert result["candle_integrity_is_global_veto"] is False
    assert result["execution_enabled"] is False


def test_position_risk_guardian_status_is_advisory_only():
    r = client.get('/api/position-risk/status')
    assert r.status_code == 200
    assert r.json()['execution_enabled'] is False


def test_dxy_refresh_keeps_fresh_last_valid_value_on_provider_failure(monkeypatch):
    import time
    now = int(time.time() * 1000)
    old_snapshot = {
        "quotes": {},
        "news": {"status": "clear"},
        "bars": {},
        "dxy": {"status": "valid", "trend": "SELL", "value": 104.5,
                "timeframe": "D1", "method": "BiQuote DXY daily change",
                "ts": now - 5 * 60_000, "source": "BiQuote DXY"},
        "dxy_candles": [{"ts": now - 3_600_000, "close": 104.5}],
    }
    monkeypatch.setitem(api_server._state, "snapshot", old_snapshot)
    monkeypatch.setattr(api_server, "_get_dxy_client", lambda: None)
    monkeypatch.setattr(api_server, "_schedule_forecast_refresh", lambda: None)

    class FailedBiQuoteDxy:
        def fetch(self, now_ms=None):
            return {"status": "unknown", "trend": "UNKNOWN", "value": None,
                    "timeframe": "D1", "method": "BiQuote DXY daily change",
                    "ts": None, "source": "BiQuote DXY", "reason": "temporary provider failure"}
        def fetch_candles(self, timeframe, limit):
            return {"valid": False, "candles": [], "reason": "temporary candle failure"}

    monkeypatch.setattr(api_server, "_get_biquote_dxy_client", lambda: FailedBiQuoteDxy())
    api_server._refresh_dxy()
    updated = api_server._state["snapshot"]
    assert updated["dxy"]["status"] == "valid"
    assert updated["dxy"]["trend"] == "SELL"
    assert updated["dxy"]["refresh_status"] == "cached_valid_fallback"
    assert updated["provider_status"]["dxy"] == "cached_valid"
    assert updated["dxy_candles"] == old_snapshot["dxy_candles"]


def test_run_gated_scan_preserves_signal_rationale_and_fundamental_context(monkeypatch):
    signal = {
        "engine": "SCALP", "direction": "BUY", "score": 2.8,
        "entry": 1.1000, "stop_loss": 1.0990, "take_profits": [1.1020],
        "signal_id": "EURUSD:SCALP:BUY:12345", "signal_candle_ts_ms": 12345,
        "rationale": ["DXY و واکنش خبر با جهت ستاپ هم‌سو هستند."],
        "fundamental_context": {
            "dxy_trend": "SELL", "dxy_alignment": True,
            "calendar_status": "caution", "macro_alignment_score": 0.5,
        },
    }
    fake_v3 = {
        "symbols": {
            "EURUSD": {
                "signals": [signal],
                "engine_diagnostics": {"SCALP": {"status": "SIGNAL", "reasons": []}},
                "market_regime": {}, "predictive_brain": {}, "context": {}, "eight_core": {},
            }
        },
        "eight_core": {},
    }
    monkeypatch.setattr(api_server, "run_v3", lambda _snapshot: fake_v3)
    monkeypatch.setattr(api_server, "evaluate_scan_candle_gate", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(api_server, "swing_risk_monitor", lambda *_args, **_kwargs: [])
    result = api_server._run_gated_scan({"bars": {}})
    item = result["symbols"]["EURUSD"]["SCALP"]
    assert item["rationale"] == signal["rationale"]
    assert item["fundamental_context"]["dxy_alignment"] is True
    assert item["market_context"]["calendar_status"] == "caution"


def test_news_effect_overlay_endpoint_only_activates_after_verified_m5_reaction():
    now = int(time.time() * 1000)
    event_at = now - 7 * 60_000
    published = now - 6 * 60_000
    api_server._state["snapshot"] = {
        "quotes": {}, "dxy": {},
        "news": {"events": [{
            "currency": "USD", "impact": "high", "name": "US CPI",
            "event_at_ms": event_at, "actual": 3.4, "forecast": 3.1,
            "actual_published_at_ms": published,
        }]},
        "bars": {"EURUSD": {"M5": [
            {"ts": now - 11 * 60_000, "close": 1.1000, "complete": True},
            {"ts": now - 6 * 60_000, "close": 1.0998, "complete": True},
        ]}, "GBPUSD": {"M5": []}},
    }
    result = api_server.news_effect_overlay_status()
    overlay = result["overlays"]["EURUSD"]
    assert result["state"] == "ACTIVE"
    assert overlay["active"] is True
    assert overlay["currency"] == "USD"
    assert overlay["effect"] == "STRENGTHENING"
    assert overlay["expires_at_ms"] - overlay["confirmed_at_ms"] == 5 * 60_000
    assert result["execution_enabled"] is False
