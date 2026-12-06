import json
import threading
import time

import pytest

from tiingo_fx_adapter import TiingoError
from tiingo_fx_stream import TiingoFxStream


def packet(symbol='eurusd', ts='2026-12-05T12:00:00Z', bid=1.08, ask=1.08005):
    return json.dumps({'service': 'fx', 'messageType': 'A',
        'data': ['Q', symbol, ts, 100, bid, (bid + ask) / 2, 100, ask]})


def test_stream_requires_token():
    stream = TiingoFxStream(token='')
    with pytest.raises(TiingoError, match='not configured'):
        stream.start()


def test_stream_accepts_fresh_quotes_and_calls_consumer():
    seen = []
    stream = TiingoFxStream(token='secret', on_quote=lambda s, q: seen.append((s, q)))
    stream._on_message(None, packet())
    assert stream.latest_quotes()['EURUSD']['bid'] == 1.08
    assert seen[0][0] == 'EURUSD'
    status = stream.status(now_ms=1796472000000)
    assert status['quotes']['EURUSD']['received'] is True


def test_stream_rejects_out_of_order_quote():
    stream = TiingoFxStream(token='secret')
    stream._on_message(None, packet(ts='2026-12-05T12:00:02Z', bid=1.081, ask=1.0811))
    stream._on_message(None, packet(ts='2026-12-05T12:00:01Z', bid=1.079, ask=1.0791))
    assert stream.latest_quotes()['EURUSD']['bid'] == 1.081


def test_consumer_exception_does_not_escape_or_kill_handler():
    def broken(*args):
        raise RuntimeError('consumer secret failure')
    stream = TiingoFxStream(token='secret', on_quote=broken)
    stream._on_message(None, packet())
    assert stream.latest_quotes()['EURUSD']['bid'] == 1.08
    assert stream.status()['last_error'] == 'quote consumer callback failed'


def test_websocket_error_does_not_expose_error_text_or_token():
    stream = TiingoFxStream(token='very-secret-token')
    stream._on_error(None, RuntimeError('very-secret-token in library exception'))
    status = stream.status()
    assert 'very-secret-token' not in str(status)
    assert status['connected'] is False
    assert status['last_error'] == 'websocket error: RuntimeError'


def test_missing_or_stale_quote_is_not_fresh():
    stream = TiingoFxStream(token='secret', stale_after_seconds=30)
    status = stream.status(now_ms=1796472000000)
    assert status['quotes']['EURUSD']['fresh'] is False
