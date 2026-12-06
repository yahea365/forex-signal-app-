import pytest
from multi_symbol_quote_supervisor_step47 import MultiSymbolQuoteSupervisor
NOW=1_800_000_000_000

def q(symbol, source, bid):
    return {"symbol":symbol,"source":source,"source_timestamp_utc_ms":NOW-100,
            "received_at_utc_ms":NOW-50,"connected":True,"bid":bid,"ask":bid+0.0001}

def test_two_symbols_are_evaluated_independently_and_fail_closed():
    s=MultiSymbolQuoteSupervisor()
    for sym, price in (("EURUSD",1.08),("GBPUSD",1.27)):
        s.add(q(sym,"feed_a",price)); s.add(q(sym,"feed_b",price+0.00001))
    result=s.evaluate(now_utc_ms=NOW)
    assert result["overall_status"] == "HEALTHY"
    assert result["signal_eligible"] is False
    assert result["symbols"]["EURUSD"]["scalp_data_eligible"] is True

def test_unknown_symbol_rejected():
    with pytest.raises(ValueError): MultiSymbolQuoteSupervisor().add(q("USDJPY","feed",1.0))
