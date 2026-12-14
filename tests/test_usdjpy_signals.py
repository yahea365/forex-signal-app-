from types import SimpleNamespace
from app.quant_lab.usdjpy_signals import analyze_usdjpy, PIP_SIZE, PRICE_DECIMALS


def _bars(n, start=150.0, step=.012, frame=3600000):
    out=[]
    p=start
    for i in range(n):
        c=p+step
        out.append(SimpleNamespace(time=str((i+1)*frame),open=p,high=max(p,c)+.025,
                                   low=min(p,c)-.025,close=c,volume=None))
        p=c
    return out


def test_usdjpy_uses_jpy_pip_and_three_decimals():
    m=SimpleNamespace(symbol="USDJPY",bid=155.123,ask=155.133,data_age_seconds=2,
                      h1=_bars(100),h4=_bars(100,frame=4*3600000),
                      m15=_bars(100,frame=900000),d1=[])
    r=analyze_usdjpy(m,{"now_ms":10**15})
    assert r["pip_size"]==.01 and r["price_decimals"]==3
    assert r["symbol"]=="USDJPY"
    for s in r["signals"]:
        # Every USDJPY trade price must use the JPY quote convention.
        assert s["pip_size"] == PIP_SIZE == 0.01
        assert s["price_decimals"] == PRICE_DECIMALS == 3
        assert round(s["entry"], 3) == s["entry"]
        assert round(s["stop_loss"], 3) == s["stop_loss"]
        assert 1 <= len(s["take_profits"]) <= 3
        assert all(round(level, 3) == level for level in s["take_profits"])
        if s["direction"] == "BUY":
            assert s["stop_loss"] < s["entry"] < s["take_profits"][0]
            assert s["take_profits"] == sorted(s["take_profits"])
        else:
            assert s["take_profits"][0] < s["entry"] < s["stop_loss"]
            assert s["take_profits"] == sorted(s["take_profits"], reverse=True)
        assert s["motor_marker"] == s["engine"]
        assert s["score_kind"] == "ENGINE_STRENGTH_UNCALIBRATED"
        assert -1.0 <= s["engine_score_raw"] <= 1.0
        assert s["score_scale_max"] == 5.0
        assert s["execution_enabled"] is False


def test_carry_engine_is_unavailable_without_validated_rate_data():
    m=SimpleNamespace(symbol="USDJPY",bid=155.1,ask=155.11,data_age_seconds=2,
                      h1=_bars(100),h4=_bars(100,frame=4*3600000),m15=_bars(100,frame=900000))
    r=analyze_usdjpy(m,{})
    assert r["motors"]["USDJPY-CARRY"]["available"] is False
    assert r["motors"]["USDJPY-CARRY"]["reason"]=="VALIDATED_USD_JPY_RATE_DIFFERENTIAL_UNAVAILABLE"


def test_invalid_quote_fails_closed_without_signals():
    m=SimpleNamespace(symbol="USDJPY",bid=155.1,ask=155.1,data_age_seconds=2,h1=[],h4=[],m15=[])
    r=analyze_usdjpy(m,{})
    assert r["state"]=="WAIT" and not r["signals"]


def test_other_symbols_are_not_processed():
    m=SimpleNamespace(symbol="XAUUSD",bid=2000,ask=2000.1,data_age_seconds=1,h1=[],h4=[],m15=[])
    r=analyze_usdjpy(m,{})
    assert r["state"]=="UNSUPPORTED_SYMBOL"

def test_validated_dxy_softly_adjusts_usdjpy_trend_only():
    m=SimpleNamespace(symbol="USDJPY",bid=155.123,ask=155.133,data_age_seconds=2,
                      h1=_bars(100),h4=_bars(100,frame=4*3600000),m15=_bars(100,frame=900000))
    now=1_800_000_000_000
    base=analyze_usdjpy(m,{"now_ms":now})
    with_dxy=analyze_usdjpy(m,{"now_ms":now,"dxy":{"status":"FRESH","trend":"BUY",
        "source":"test-provider","ts":now-1000}})
    assert with_dxy["macro_context"]["dxy"]["state"]=="VALIDATED"
    assert with_dxy["motors"]["USDJPY-TREND"]["score"] >= base["motors"]["USDJPY-TREND"]["score"]
    assert with_dxy["execution_enabled"] is False



def test_all_six_usdjpy_motors_activate_only_with_validated_inputs():
    from app.quant_lab.usdjpy_signals import MOTOR_IDS
    h1 = _bars(100)
    # Force a completed H1 close above the prior 20-bar high for breakout.
    h1[-1].close = h1[-2].high + 0.01
    h1[-1].high = h1[-1].close + 0.02
    m = SimpleNamespace(
        symbol="USDJPY", bid=151.123, ask=151.133, data_age_seconds=2,
        h1=h1, h4=_bars(100, frame=4*3600000),
        m15=_bars(100, frame=900000), d1=[],
    )
    now = 1_800_000_000_000
    snapshot = {
        "now_ms": now,
        "session_context": {
            "state": "VALIDATED", "session": "TEST",
            "session_high": 150.5, "session_low": 149.5,
            "source": "closed_M15_UTC_session_range",
        },
        "rate_differentials": {
            "USDJPY": {
                "annualized_pct": 4.0, "status": "VALIDATED",
                "source": "test-central-bank-feed", "ts": now - 1_000,
            }
        },
    }
    result = analyze_usdjpy(m, snapshot)
    assert set(result["motors"]) == set(MOTOR_IDS)
    assert all(result["motors"][motor]["available"] for motor in MOTOR_IDS)
    assert {signal["motor_id"] for signal in result["signals"]} == set(MOTOR_IDS)
    assert all(signal["execution_enabled"] is False for signal in result["signals"])



def test_session_breakout_uses_dst_aware_london_local_time():
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from app.quant_lab.usdjpy_signals import _derive_session_context

    london = ZoneInfo("Europe/London")
    now = datetime(2026, 7, 1, 10, 30, tzinfo=london)
    bars = []
    first = datetime(2026, 7, 1, 8, 0, tzinfo=london)
    for i in range(10):
        stamp = first + timedelta(minutes=15*i)
        ts_ms = int(stamp.timestamp()*1000)
        close = 155.0 + i*0.01
        bars.append(SimpleNamespace(
            time=str(ts_ms), high=close+0.02, low=close-0.02, close=close
        ))
    result = _derive_session_context(
        SimpleNamespace(m15=bars), int(now.timestamp()*1000)
    )
    assert result["state"] == "VALIDATED"
    assert result["session"] == "LONDON"
    assert result["timezone"] == "Europe/London"
    assert result["bars"] == 9
