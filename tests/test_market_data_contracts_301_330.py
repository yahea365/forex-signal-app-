import pytest
from app.market_data_contracts_301_330 import (
    MarketDataContractError, normalize_quote, validate_ohlc_bars,
    context_readiness, scalp_data_readiness,
)

NOW = 1_800_000_000_000
def quote(**changes):
    x = dict(symbol="EURUSD", bid=1.1, ask=1.1001, source="Provider-A",
             timestamp_utc_ms=NOW-1000, received_at_utc_ms=NOW-900)
    x.update(changes)
    return x

@pytest.mark.parametrize("changes", [
    {"symbol":"USDJPY"}, {"symbol":""}, {"bid":0}, {"ask":0},
    {"bid":True}, {"ask":float("nan")}, {"bid":float("inf")},
    {"ask":1.0}, {"source":""}, {"timestamp_utc_ms":True},
    {"timestamp_utc_ms":NOW+1}, {"received_at_utc_ms":NOW+1},
    {"received_at_utc_ms":NOW-2000}, {"timestamp_utc_ms":NOW-6000},
])
def test_quote_rejects_invalid_or_unsafe_inputs(changes):
    with pytest.raises(MarketDataContractError):
        normalize_quote(quote(**changes), now_utc_ms=NOW)

def test_quote_normalizes_supported_symbol():
    q = normalize_quote(quote(symbol=" eurusd "), now_utc_ms=NOW)
    assert q.symbol == "EURUSD" and q.mid > 1 and q.spread > 0

def test_quote_rejects_non_object():
    with pytest.raises(MarketDataContractError):
        normalize_quote([], now_utc_ms=NOW)

def valid_bars():
    # M5 timestamps aligned to epoch boundaries; latest candle is closed.
    end = (NOW // 300000) * 300000 - 300000
    return [{"timestamp_utc_ms": end-300000, "open":1.1,"high":1.2,"low":1.0,"close":1.15},
            {"timestamp_utc_ms": end, "open":1.15,"high":1.2,"low":1.1,"close":1.18}]

def test_valid_closed_bars_accepted():
    bars=validate_ohlc_bars(valid_bars(), timeframe="M5", now_utc_ms=NOW, max_age_ms=300000)
    assert len(bars)==2

@pytest.mark.parametrize("mutator", [
    lambda b: b[:1],
    lambda b: [b[0], dict(b[1], high=1.0)],
    lambda b: [b[1], b[0]],
    lambda b: [b[0], dict(b[1], timestamp_utc_ms=b[0]["timestamp_utc_ms"])],
    lambda b: [b[0], dict(b[1], timestamp_utc_ms=b[1]["timestamp_utc_ms"]+1)],
    lambda b: [b[0], dict(b[1], timestamp_utc_ms=b[1]["timestamp_utc_ms"]+300000)],
    lambda b: [b[0], dict(b[1], timestamp_utc_ms=NOW)],
])
def test_bars_reject_incomplete_or_invalid_history(mutator):
    with pytest.raises(MarketDataContractError):
        validate_ohlc_bars(mutator(valid_bars()), timeframe="M5",
                           now_utc_ms=NOW, max_age_ms=300000)

def test_bars_reject_unknown_timeframe():
    with pytest.raises(MarketDataContractError):
        validate_ohlc_bars(valid_bars(), timeframe="M1", now_utc_ms=NOW, max_age_ms=1)

def test_context_unknown_without_evidence():
    result=context_readiness(dxy=None, calendar=None, now_utc_ms=NOW)
    assert result["status"]=="UNKNOWN" and not result["signal_context_allowed"]

def test_context_ready_only_with_verified_fresh_sources():
    d={"timestamp_utc_ms":NOW-1000,"verified":True,"source":"DXY-provider"}
    c={"timestamp_utc_ms":NOW-1000,"verified":True,"source":"Calendar-provider"}
    assert context_readiness(dxy=d,calendar=c,now_utc_ms=NOW)["status"]=="READY"

def test_context_blocks_unverified_sources():
    d={"timestamp_utc_ms":NOW-1000,"verified":False,"source":"x"}
    c={"timestamp_utc_ms":NOW-1000,"verified":True,"source":"y"}
    assert not context_readiness(dxy=d,calendar=c,now_utc_ms=NOW)["signal_context_allowed"]

def test_context_blocks_stale_sources():
    d={"timestamp_utc_ms":NOW-4_000_000,"verified":True,"source":"x"}
    c={"timestamp_utc_ms":NOW-1000,"verified":True,"source":"y"}
    assert "DXY_STALE" in context_readiness(dxy=d,calendar=c,now_utc_ms=NOW)["reasons"]

def test_scalp_blocks_without_m5():
    q=normalize_quote(quote(),now_utc_ms=NOW)
    assert not scalp_data_readiness(quote=q,m5_bars=None,now_utc_ms=NOW)["signal_allowed"]

def test_scalp_blocks_insufficient_m5():
    q=normalize_quote(quote(),now_utc_ms=NOW)
    assert "MINIMUM_M5_HISTORY_REQUIRED" in scalp_data_readiness(
        quote=q,m5_bars=valid_bars(),now_utc_ms=NOW)["reasons"]
