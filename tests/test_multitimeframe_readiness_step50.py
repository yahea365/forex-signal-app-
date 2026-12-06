from multi_timeframe_readiness_step50 import MultiTimeframeReadiness
NOW=1_799_971_200_000
D={"M5":300_000,"M15":900_000,"H1":3_600_000,"H4":14_400_000,"D1":86_400_000}

def rows(tf):
    n=D[tf]
    return [{"ts": NOW-3*n+i*n, "open":1.1,"high":1.11,"low":1.09,"close":1.105,"complete":True} for i in range(3)]

def test_scalp_and_swing_ready_with_all_frames():
    r=MultiTimeframeReadiness(min_bars={k:2 for k in D}, max_age_ms={k:2*D[k] for k in D}).evaluate({k:rows(k) for k in D},now_utc_ms=NOW)
    assert r["SCALP"]["status"]=="READY" and r["SWING"]["status"]=="READY"

def test_scalp_waits_when_m5_missing_but_swing_can_be_ready():
    data={k:rows(k) for k in D}; data.pop("M5")
    r=MultiTimeframeReadiness(min_bars={k:2 for k in D}, max_age_ms={k:2*D[k] for k in D}).evaluate(data,now_utc_ms=NOW)
    assert r["SCALP"]["status"]=="WAIT" and r["SWING"]["status"]=="READY"

def test_no_signal_or_execution_permission():
    r=MultiTimeframeReadiness().evaluate({},now_utc_ms=NOW)
    assert r["signal_eligible"] is False and r["execution_enabled"] is False
