from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.quant_lab.eu_gu_research_overlay import analyze_eu_gu_overlay


def _bars(count=100, start=1.0800, step=0.00012, frame_ms=3_600_000, start_ms=1_800_000_000_000):
    rows = []
    price = start
    for i in range(count):
        close = price + step
        rows.append(SimpleNamespace(
            time=str(start_ms + i * frame_ms), open=price,
            high=max(price, close) + 0.00008,
            low=min(price, close) - 0.00008, close=close, volume=None,
        ))
        price = close
    return rows


def _market(symbol):
    if symbol == "GBPUSD":
        start = 1.2600
    else:
        start = 1.0800
    return SimpleNamespace(
        symbol=symbol, bid=start + 0.01, ask=start + 0.0101,
        data_age_seconds=2, h1=_bars(start=start),
        m15=_bars(start=start, frame_ms=900_000), h4=[], d1=[],
    )


def test_overlay_supports_eurusd_and_gbpusd_with_pair_specific_precision():
    for symbol in ("EURUSD", "GBPUSD"):
        result = analyze_eu_gu_overlay(_market(symbol), {"now_ms": 1_800_000_000_000})
        assert result["symbol"] == symbol
        assert result["pair_config"]["pip_size"] == 0.0001
        assert result["pair_config"]["decimals"] == 5
        assert result["execution_enabled"] is False
        assert set(result["motors"]) == {"BREAKOUT", "MOMENTUM", "SESSION_BREAKOUT", "CARRY"}


def test_momentum_fails_closed_when_h1_atr_is_unavailable():
    market = _market("EURUSD")
    market.h1 = _bars(10)
    result = analyze_eu_gu_overlay(market, {"now_ms": 1_800_000_000_000})
    assert result["motors"]["MOMENTUM"]["available"] is False
    assert result["motors"]["MOMENTUM"]["reason"] == "BOTH_TIMEFRAME_ATR_HISTORY_REQUIRED"


def test_carry_requires_validated_fresh_pair_rate_differential():
    market = _market("GBPUSD")
    now = 1_800_000_000_000
    missing = analyze_eu_gu_overlay(market, {"now_ms": now})
    assert missing["motors"]["CARRY"]["available"] is False
    valid = analyze_eu_gu_overlay(market, {"now_ms": now, "rate_differentials": {
        "GBPUSD": {"annualized_pct": 2.0, "status": "VALIDATED",
                   "source": "test-central-bank-feed", "ts": now - 1000}
    }})
    assert valid["motors"]["CARRY"]["available"] is True
    assert valid["motors"]["CARRY"]["score"] == 0.35


def test_stale_carry_is_unavailable():
    market = _market("EURUSD")
    now = 1_800_000_000_000
    result = analyze_eu_gu_overlay(market, {"now_ms": now, "rate_differentials": {
        "EURUSD": {"annualized_pct": 3.0, "status": "VALIDATED",
                   "source": "test-feed", "ts": now - 25 * 60 * 60_000}
    }})
    assert result["motors"]["CARRY"]["available"] is False


def test_breakout_uses_prior_twenty_h1_bars_not_trigger_bar():
    market = _market("EURUSD")
    rows = _bars(40)
    rows[-1].close = max(x.high for x in rows[-21:-1]) + 0.0002
    rows[-1].high = rows[-1].close + 0.0001
    market.h1 = rows
    result = analyze_eu_gu_overlay(market, {"now_ms": 1_800_000_000_000})
    assert result["motors"]["BREAKOUT"]["available"] is True
    assert result["motors"]["BREAKOUT"]["score"] == 0.8


def test_invalid_quote_returns_wait_without_signals():
    market = _market("EURUSD")
    market.ask = market.bid
    result = analyze_eu_gu_overlay(market, {})
    assert result["state"] == "WAIT"
    assert result["signals"] == []
