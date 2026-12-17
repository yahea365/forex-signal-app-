from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.quant_lab.eu_gu_research_overlay import analyze_eu_gu_overlay


def _bars(count=100, start=1.0800, step=0.00012, frame_ms=3_600_000, start_ms=1_799_000_000_000):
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
        m15=_bars(start=start, frame_ms=900_000), h4=[],
        d1=_bars(start= start, frame_ms=86_400_000, start_ms=1_790_000_000_000),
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
        "GBPUSD": {"annualized_pct": 2.0, "status": "VALIDATED", "formula": "BOE_MINUS_FED",
                   "source": "test-central-bank-feed", "ts": now - 1000}
    }})
    assert valid["motors"]["CARRY"]["available"] is True
    assert valid["motors"]["CARRY"]["score"] == 0.35
    assert valid["motors"]["CARRY"]["directional_signal_eligible"] is False
    assert valid["motors"]["CARRY"]["role"] == "NON_DIRECTIONAL_MACRO_CONTEXT_ONLY"
    assert not any(x["motor_id"] == "GBPUSD-CARRY" for x in valid["signals"])


def test_stale_carry_is_unavailable():
    market = _market("EURUSD")
    now = 1_800_000_000_000
    result = analyze_eu_gu_overlay(market, {"now_ms": now, "rate_differentials": {
        "EURUSD": {"annualized_pct": 3.0, "status": "VALIDATED", "formula": "ECB_MINUS_FED",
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



def test_session_breakout_uses_closed_local_session_bars_with_dst_timezone():
    london = ZoneInfo("Europe/London")
    now = datetime(2026, 7, 1, 10, 30, tzinfo=london)
    market = _market("EURUSD")
    rows = []
    first = datetime(2026, 7, 1, 8, 0, tzinfo=london)
    price = 1.09
    for i in range(10):
        stamp = first + timedelta(minutes=15 * i)
        close = price + 0.0001
        rows.append(SimpleNamespace(
            time=str(int(stamp.timestamp() * 1000)), open=price,
            high=max(price, close) + 0.00005,
            low=min(price, close) - 0.00005, close=close, volume=None,
        ))
        price = close
    rows[-1].close = max(row.high for row in rows[:-1]) + 0.0002
    rows[-1].high = rows[-1].close + 0.00005
    market.m15 = rows
    result = analyze_eu_gu_overlay(market, {"now_ms": int(now.timestamp() * 1000)})
    session = result["motors"]["SESSION_BREAKOUT"]
    assert session["available"] is True
    assert session["score"] == 0.75
    assert session["session"]["timezone"] == "Europe/London"


def test_generated_pair_candidate_has_directionally_valid_stops_and_targets():
    market = _market("EURUSD")
    rows = _bars(40)
    rows[-1].close = max(x.high for x in rows[-21:-1]) + 0.0002
    rows[-1].high = rows[-1].close + 0.0001
    market.h1 = rows
    result = analyze_eu_gu_overlay(market, {"now_ms": 1_800_000_000_000})
    candidates = [x for x in result["signals"] if x["motor_id"] == "EURUSD-BREAKOUT"]
    assert candidates
    signal = candidates[0]
    assert signal["price_decimals"] == 5
    assert signal["pip_size"] == 0.0001
    if signal["direction"] == "BUY":
        assert signal["stop_loss"] < signal["entry"] < signal["take_profits"][0]
    else:
        assert signal["take_profits"][0] < signal["entry"] < signal["stop_loss"]
    assert signal["execution_enabled"] is False
    assert signal["status"] == "RESEARCH_ONLY"
    assert signal["operational_eligibility"] == "NOT_APPROVED_PENDING_OOS_AND_ECONOMIC_VALIDATION"



def test_carry_rejects_wrong_base_quote_rate_formula():
    market = _market("GBPUSD")
    now = 1_800_000_000_000
    result = analyze_eu_gu_overlay(market, {"now_ms": now, "rate_differentials": {
        "GBPUSD": {"annualized_pct": 2.0, "status": "VALIDATED", "formula": "ECB_MINUS_FED",
                   "source": "wrong-pair-feed", "ts": now - 1000}
    }})
    assert result["motors"]["CARRY"]["available"] is False


def test_recent_h1_gap_disables_breakout_instead_of_bridging_missing_data():
    market = _market("EURUSD")
    rows = _bars(40)
    rows[-1].time = str(int(rows[-2].time) + 3 * 60 * 60_000)
    rows[-1].close = max(x.high for x in rows[-21:-1]) + 0.0002
    rows[-1].high = rows[-1].close + 0.0001
    market.h1 = rows
    result = analyze_eu_gu_overlay(market, {"now_ms": 1_800_000_000_000})
    assert result["motors"]["BREAKOUT"]["available"] is False
    assert result["motors"]["BREAKOUT"]["reason"] == "RECENT_H1_GAP_OR_HISTORY_INSUFFICIENT"



def test_future_quote_timestamp_fails_closed():
    market = _market("EURUSD")
    market.data_age_seconds = -1
    result = analyze_eu_gu_overlay(market, {"now_ms": 1_800_000_000_000})
    assert result["state"] == "WAIT"
    assert result["signals"] == []


def test_london_new_york_overlap_is_explicit_and_uses_intersection_window():
    # 2026-07-01 15:00 UTC is inside both local 08:00-17:00 windows.
    now = datetime(2026, 7, 1, 15, 0, tzinfo=ZoneInfo("UTC"))
    market = _market("EURUSD")
    rows = []
    first = datetime(2026, 7, 1, 12, 30, tzinfo=ZoneInfo("UTC"))
    price = 1.09
    for i in range(10):
        stamp = first + timedelta(minutes=15 * i)
        close = price + 0.0001
        rows.append(SimpleNamespace(
            time=str(int(stamp.timestamp() * 1000)), open=price,
            high=max(price, close) + 0.00005,
            low=min(price, close) - 0.00005, close=close, volume=None,
        ))
        price = close
    rows[-1].close = max(row.high for row in rows[:-1]) + 0.0002
    rows[-1].high = rows[-1].close + 0.00005
    market.m15 = rows
    result = analyze_eu_gu_overlay(market, {"now_ms": int(now.timestamp() * 1000)})
    session = result["motors"]["SESSION_BREAKOUT"]["session"]
    assert session["session"] == "LONDON_NEW_YORK_OVERLAP"
    assert session["active_sessions"] == ["Europe/London", "America/New_York"]
    assert session["timezone"] == "UTC"
