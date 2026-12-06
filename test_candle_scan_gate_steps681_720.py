from candle_scan_gate_steps681_720 import evaluate_scan_candle_gate

def test_missing_snapshot_waits_and_never_executes():
    result = evaluate_scan_candle_gate(None, now_ms=1_000_000)
    assert result["status"] == "WAIT"
    assert result["analysis_permitted"] is False
    assert result["orders_sent"] == 0 and result["execution_enabled"] is False

def test_incomplete_symbol_waits():
    result = evaluate_scan_candle_gate({"bars": {"EURUSD": {"M5": []}}}, now_ms=1_000_000)
    assert result["status"] == "WAIT"
    assert result["analysis_permitted"] is False
