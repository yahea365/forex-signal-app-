from candle_integrity_bridge_steps641_680 import audit_candle_series
from final_acceptance_gates_steps801_1100 import audit_bid_ask_rows


def _candle(ts):
    return [{"ts": ts, "open": 1.1, "high": 1.2, "low": 1.0, "close": 1.15}]


def test_candle_audit_rejects_boolean_and_fractional_timestamps():
    assert audit_candle_series(_candle(True), "M5", now_ms=1_000_000)["status"] == "WAIT"
    assert audit_candle_series(_candle(1000.5), "M5", now_ms=1_000_000)["status"] == "WAIT"


def test_bid_ask_audit_rejects_boolean_prices():
    assert audit_bid_ask_rows([{"ts": 1, "bid": True, "ask": 1.2}])["status"] == "WAIT"
    assert audit_bid_ask_rows([{"ts": 1, "bid": 1.1, "ask": False}])["status"] == "WAIT"
