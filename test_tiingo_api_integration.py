from app import api_server


def test_stream_quote_merge_preserves_unknown_context_and_existing_bars():
    with api_server._lock:
        api_server._state['snapshot'] = {
            'quotes': {},
            'dxy': {'trend': 'UNKNOWN', 'ts': None, 'source': None},
            'news': {'status': 'unknown', 'checked_at': None, 'source': None},
            'bars': {'EURUSD': {'M5': [{'ts': 1}]}}
        }
    quote = {'bid': 1.08, 'ask': 1.08005, 'ts': 1796472000000,
             'source': 'Tiingo FX WebSocket (beta)'}
    api_server._accept_tiingo_quote('EURUSD', quote)
    with api_server._lock:
        snapshot = api_server._state['snapshot']
    assert snapshot['quotes']['EURUSD'] == quote
    assert snapshot['bars']['EURUSD']['M5'] == [{'ts': 1}]
    assert snapshot['dxy']['trend'] == 'UNKNOWN'
    assert snapshot['news']['status'] == 'unknown'


def test_provider_status_endpoint_does_not_claim_connection_without_stream(monkeypatch):
    monkeypatch.delenv('TIINGO_API_TOKEN', raising=False)
    previous = api_server._tiingo_stream
    api_server._tiingo_stream = None
    try:
        result = api_server.tiingo_status()
        assert result['configured'] is False
        assert result['started'] is False
        assert result['connected'] is False
    finally:
        api_server._tiingo_stream = previous


def test_candle_merge_preserves_quotes_and_unknown_context():
    with api_server._lock:
        api_server._state['snapshot'] = {
            'quotes': {'EURUSD': {'bid': 1.08, 'ask': 1.08005, 'ts': 123, 'source': 'test'}},
            'dxy': {'trend': 'UNKNOWN', 'ts': None, 'source': None},
            'news': {'status': 'unknown', 'checked_at': None, 'source': None},
            'bars': {},
        }
    candles = {s: {tf: [] for tf in ('M5', 'M15', 'H1', 'H4', 'D1')}
               for s in ('EURUSD', 'GBPUSD')}
    api_server._accept_tiingo_candles(candles)
    with api_server._lock:
        snapshot = api_server._state['snapshot']
    assert snapshot['quotes']['EURUSD']['bid'] == 1.08
    assert snapshot['bars'] == candles
    assert snapshot['dxy']['trend'] == 'UNKNOWN'
    assert snapshot['news']['status'] == 'unknown'
    assert snapshot['provider_status']['complete_for_signals'] is False
