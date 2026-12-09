from app.quant_lab.engine import forecast_snapshot, forecast_symbol, MODEL_VERSION


def _snapshot(n=220, step=900000):
    rows=[]
    price=1.0800
    for i in range(n):
        # Deterministic gentle oscillation; synthetic data is for contract tests only.
        delta=(0.00004 if i % 3 else -0.000025)
        op=price
        price += delta
        rows.append({"ts": (i+1)*step, "open": op, "high": max(op,price)+0.00008,
                     "low": min(op,price)-0.00008, "close": price})
    return {"now_ms": n*step, "bars": {"EURUSD": {"M15": rows}, "GBPUSD": {"M15": rows}}}


def test_forecast_contract_and_determinism():
    snap=_snapshot()
    a=forecast_snapshot(snap)
    b=forecast_snapshot(snap)
    assert a["model_version"] == MODEL_VERSION
    assert a["execution_enabled"] is False
    assert a["symbols"]["EURUSD"] == b["symbols"]["EURUSD"]
    item=a["symbols"]["EURUSD"]
    assert item["state"] == "FORECAST"
    assert item["calibration"] == "UNCALIBRATED"
    assert set(item["horizons"]) == {"30m", "4h", "24h"}
    for horizon in item["horizons"].values():
        assert abs(sum(horizon["probabilities"].values()) - 1.0) < 0.002


def test_insufficient_history_abstains():
    snap=_snapshot(80)
    out=forecast_symbol(snap, "EURUSD")
    assert out["state"] == "WAIT"


def test_gap_breaks_contiguous_tail():
    snap=_snapshot()
    snap["bars"]["EURUSD"]["M15"][100]["ts"] += 8*60*60*1000
    out=forecast_symbol(snap, "EURUSD")
    assert out["state"] == "WAIT"


def test_stale_data_abstains():
    snap=_snapshot()
    snap["now_ms"] += 60*60*1000
    out=forecast_symbol(snap, "EURUSD")
    assert out["state"] == "WAIT"
