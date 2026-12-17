import time

from workspace_agent.protection import evaluate_protection_alerts


def adverse_rows(now_ms, interval_ms, symbol="EURUSD"):
    start = 1.0800 if symbol != "USDJPY" else 155.0
    rows=[]
    for i in range(80):
        price = start + i * (0.00015 if symbol != "USDJPY" else 0.015)
        if i >= 74:
            price -= (i-73) * (0.00065 if symbol != "USDJPY" else 0.065)
        width = 0.00010 if symbol != "USDJPY" else 0.010
        rows.append({
            "ts": now_ms - (79-i)*interval_ms,
            "open": price + width*0.1,
            "high": price + width,
            "low": price - width,
            "close": price - width*0.1,
            "complete": True,
        })
    # Final confirmed close breaks the previous local low with a large adverse body.
    rows[-1]["open"] = rows[-2]["close"] + (0.0007 if symbol != "USDJPY" else 0.07)
    rows[-1]["close"] = rows[-2]["low"] - (0.0008 if symbol != "USDJPY" else 0.08)
    rows[-1]["high"] = rows[-1]["open"] + (0.0001 if symbol != "USDJPY" else 0.01)
    rows[-1]["low"] = rows[-1]["close"] - (0.0001 if symbol != "USDJPY" else 0.01)
    return rows


def test_swing_long_receives_reversal_risk_alert_from_fresh_multi_timeframe_candles():
    now=int(time.time()*1000)
    bars={
        "M15": adverse_rows(now,15*60_000),
        "H1": adverse_rows(now,60*60_000),
        "H4": adverse_rows(now,4*60*60_000),
    }
    signals=[{"signal_id":"swing-1","symbol":"EURUSD","horizon":"SWING",
              "direction":"BUY","entry":1.05,"stop_loss":1.04,
              "take_profits":[1.07,1.08,1.09],"meta_state":"ACTIVE"}]
    alerts=evaluate_protection_alerts(signals,{"EURUSD":bars},now_ms=now)
    assert alerts
    assert alerts[0]["action"] in {"PROTECT_PARTIAL_PROFIT","REVIEW_FULL_EXIT"}
    assert alerts[0]["profit_pips"] > 0
    assert alerts[0]["stop_loss"] == 1.04
    assert alerts[0]["take_profits"] == [1.07,1.08,1.09]
    assert alerts[0]["execution_enabled"] is False
    assert alerts[0]["reason_codes"]


def test_scalp_and_research_cards_do_not_create_position_protection_alerts():
    now=int(time.time()*1000)
    bars={"H1":adverse_rows(now,60*60_000),"H4":adverse_rows(now,4*60*60_000)}
    signals=[
        {"signal_id":"scalp","symbol":"EURUSD","horizon":"SCALP","direction":"BUY",
         "entry":1.05,"stop_loss":1.04,"take_profits":[1.07]},
        {"signal_id":"research","symbol":"EURUSD","horizon":"SWING","direction":"BUY",
         "entry":1.05,"stop_loss":1.04,"take_profits":[1.07],"meta_state":"WATCHLIST"},
    ]
    assert evaluate_protection_alerts(signals,{"EURUSD":bars},now_ms=now)==[]


def test_stale_candles_fail_closed_and_do_not_create_alerts():
    now=int(time.time()*1000)
    old=now-24*60*60_000
    bars={"H1":adverse_rows(old,60*60_000),"H4":adverse_rows(old,4*60*60_000)}
    signals=[{"signal_id":"old","symbol":"EURUSD","horizon":"SWING","direction":"BUY",
              "entry":1.05,"stop_loss":1.04,"take_profits":[1.07]}]
    assert evaluate_protection_alerts(signals,{"EURUSD":bars},now_ms=now)==[]
