import json

import pytest

from live_feed_contract_step39 import SessionState
from tiingo_fx_stream import TiingoFxStream
from tiingo_runtime_adapter_step43 import TiingoRuntimeAdapter


def packet(symbol='eurusd', ts='2026-12-05T12:00:00Z', bid=1.08000, ask=1.08010):
    return json.dumps({'service': 'fx', 'messageType': 'A',
        'data': ['Q', symbol, ts, 100, bid, (bid + ask) / 2, 100, ask]})


class FakeCoordinator:
    def __init__(self):
        self.connected = False
        self.quotes = []
        self.heartbeats = []
        self.failures = 0

    def transport_connected(self):
        self.connected = True
        return {'transport_connected': True}

    def transport_failed(self, retryable=True):
        self.connected = False
        self.failures += 1
        return {'transport_connected': False}

    def quote(self, quote):
        if not self.connected:
            raise RuntimeError('not connected')
        self.quotes.append(quote)
        return {'accepted': True}

    def heartbeat(self, source_timestamp_utc_ms):
        if not self.connected:
            raise RuntimeError('not connected')
        self.heartbeats.append(source_timestamp_utc_ms)
        return {'accepted': True}

    def evaluate(self, **kwargs):
        return {'status': 'WAIT', 'lifecycle': {'last_heartbeat_received_at_utc_ms': None},
                'signal_eligible': False, 'execution_enabled': False, 'is_live': False}


def make_adapter():
    coordinator = FakeCoordinator()
    stream = TiingoFxStream(token='unit-test-token')
    adapter = TiingoRuntimeAdapter(symbol='EURUSD', stream=stream, coordinator=coordinator)
    return adapter, coordinator


def test_transport_callback_wires_connection_and_quote_without_heartbeat():
    adapter, coordinator = make_adapter()
    adapter.stream._on_open(type('App', (), {'send': lambda self, payload: None})())
    adapter.stream._on_message(None, packet())
    assert coordinator.connected is True
    assert len(coordinator.quotes) == 1
    assert coordinator.heartbeats == []
    result = adapter.evaluate(session_state=SessionState.OPEN, now_utc_ms=1796472000000)
    assert result['status'] == 'WAIT'
    assert result['signal_eligible'] is False
    assert result['execution_enabled'] is False


def test_connection_close_is_propagated_as_failure():
    adapter, coordinator = make_adapter()
    adapter.stream._on_open(type('App', (), {'send': lambda self, payload: None})())
    adapter.stream._on_close(None, 1000, 'closed')
    assert coordinator.connected is False
    assert coordinator.failures == 1


def test_heartbeat_must_be_explicitly_observed_and_transport_connected():
    adapter, coordinator = make_adapter()
    with pytest.raises(RuntimeError):
        adapter.observe_provider_heartbeat(source_timestamp_utc_ms=1)
    adapter.stream._on_open(type('App', (), {'send': lambda self, payload: None})())
    adapter.observe_provider_heartbeat(source_timestamp_utc_ms=1796472000000)
    assert coordinator.heartbeats == [1796472000000]


def test_independent_observation_rejects_tiingo_alias_and_symbol_mismatch():
    adapter, _ = make_adapter()
    base = {'symbol': 'EURUSD', 'source': 'tiingo_fx', 'source_timestamp_utc_ms': 1,
            'received_at_utc_ms': 1, 'connected': True, 'bid': 1.0, 'ask': 1.1}
    with pytest.raises(ValueError):
        adapter.add_independent_observation(base)
    base['source'] = 'broker_b'
    base['symbol'] = 'GBPUSD'
    with pytest.raises(ValueError):
        adapter.add_independent_observation(base)


def test_adapter_rejects_unsupported_symbol():
    with pytest.raises(ValueError):
        TiingoRuntimeAdapter(symbol='USDJPY', stream=TiingoFxStream(token='x'))


def test_independent_observation_is_validated_and_reported_without_identity_claim():
    adapter, _ = make_adapter()
    result = adapter.add_independent_observation({
        'symbol': 'EURUSD', 'source': 'broker_b',
        'source_timestamp_utc_ms': 1796471999900,
        'received_at_utc_ms': 1796472000000,
        'connected': True, 'bid': 1.0800, 'ask': 1.0801,
    })
    assert result['accepted'] is True
    adapter.stream._on_open(type('App', (), {'send': lambda self, payload: None})())
    adapter.stream._on_message(None, packet(ts='2026-12-05T12:00:00Z'))
    report = adapter.evaluate(session_state=SessionState.OPEN, now_utc_ms=1796472000000)
    assert report['adapter']['independent_source_count'] == 1
    assert report['adapter']['source_ingress']['independence_verified'] is False
    assert report['signal_eligible'] is False


def test_adapter_pair_readiness_is_fail_closed_when_second_feed_is_missing():
    adapter, _ = make_adapter()
    result = adapter.evaluate(session_state=SessionState.OPEN, now_utc_ms=1796472000000)
    assert result["status"] == "WAIT"
    assert result["pair_readiness"]["status"] == "WAIT"
    assert "EXACTLY_TWO_FEEDS_REQUIRED" in result["pair_readiness"]["reasons"]
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
