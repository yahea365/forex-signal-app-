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
        assert round(s["entry"],3)==s["entry"]
        assert s["motor_marker"]==s["engine"]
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
