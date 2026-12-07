import importlib.util
from pathlib import Path
P=Path(__file__).with_name("candle_integrity_bridge_steps641_680.py")
spec=importlib.util.spec_from_file_location("candle_bridge",P)
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def bars(now, tf="M5", n=4):
    step=m.SUPPORTED_TIMEFRAMES[tf]
    end=now-(now%step)-step
    return [{"ts":end-(n-i-1)*step,"open":1.1,"high":1.2,"low":1.0,"close":1.15} for i in range(n)]

def test_valid_series_passes():
    now=2_000_000_000_000
    assert m.audit_candle_series(bars(now), "M5", now_ms=now)["status"]=="PASS"

def test_missing_series_waits():
    assert m.audit_candle_series([], "M5", now_ms=2_000_000_000_000)["status"]=="WAIT"

def test_unknown_timeframe_waits():
    assert m.audit_candle_series([], "M2", now_ms=2_000_000_000_000)["status"]=="WAIT"

def test_duplicate_timestamp_rejected():
    now=2_000_000_000_000; rows=bars(now); rows[1]["ts"]=rows[0]["ts"]
    assert "row_1_duplicate_timestamp" in m.audit_candle_series(rows,"M5",now_ms=now)["errors"]

def test_out_of_order_rejected():
    now=2_000_000_000_000; rows=bars(now); rows[2]["ts"]=rows[0]["ts"]
    assert any("out_of_order" in e for e in m.audit_candle_series(rows,"M5",now_ms=now)["errors"])

def test_gap_rejected():
    now=2_000_000_000_000; rows=bars(now); rows[2]["ts"]+=900_000; rows[3]["ts"]+=900_000
    assert any("time_gap" in e for e in m.audit_candle_series(rows,"M5",now_ms=now)["errors"])

def test_bad_ohlc_rejected():
    now=2_000_000_000_000; rows=bars(now); rows[0]["high"]=0.9
    assert any("ohlc_relationship" in e for e in m.audit_candle_series(rows,"M5",now_ms=now)["errors"])

def test_non_finite_rejected():
    now=2_000_000_000_000; rows=bars(now); rows[0]["close"]=float("nan")
    assert any("invalid_ohlc" in e for e in m.audit_candle_series(rows,"M5",now_ms=now)["errors"])

def test_future_timestamp_rejected():
    now=2_000_000_000_000; rows=bars(now); rows[-1]["ts"]=now+1
    assert m.audit_candle_series(rows,"M5",now_ms=now)["status"]=="WAIT"

def test_stale_series_rejected():
    now=2_000_000_000_000; rows=bars(now); rows[-1]["ts"]-=10*300_000
    assert m.audit_candle_series(rows,"M5",now_ms=now)["status"]=="WAIT"

def test_non_object_row_rejected():
    now=2_000_000_000_000; rows=bars(now); rows[0]="bad"
    assert m.audit_candle_series(rows,"M5",now_ms=now)["status"]=="WAIT"

def test_missing_snapshot_bars_wait():
    assert m.audit_snapshot_candles({},now_ms=2_000_000_000_000)["status"]=="WAIT"

def test_missing_symbol_wait():
    now=2_000_000_000_000
    assert m.audit_snapshot_candles({"bars":{}},now_ms=now)["status"]=="WAIT"

def test_no_interpolation_or_repair():
    now=2_000_000_000_000; rows=bars(now); original=[dict(x) for x in rows]
    m.audit_candle_series(rows,"M5",now_ms=now)
    assert rows==original

def test_snapshot_requires_m5_m15_h1():
    now=2_000_000_000_000
    snap={"bars":{s:{"M5":bars(now),"M15":bars(now,"M15"),"H1":bars(now,"H1")} for s in m.SUPPORTED_SYMBOLS}}
    assert m.audit_snapshot_candles(snap,now_ms=now)["status"]=="PASS"

def test_snapshot_missing_h1_wait():
    now=2_000_000_000_000
    snap={"bars":{s:{"M5":bars(now),"M15":bars(now,"M15")} for s in m.SUPPORTED_SYMBOLS}}
    assert m.audit_snapshot_candles(snap,now_ms=now)["status"]=="WAIT"
