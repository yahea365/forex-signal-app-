import math

PIP = 0.0001
M15_MS = 15 * 60 * 1000


def validate_candle(c):
    required = [
        "ts",
        "bid_open", "bid_high", "bid_low", "bid_close",
        "ask_open", "ask_high", "ask_low", "ask_close"
    ]

    for key in required:
        if key not in c:
            raise ValueError(f"Missing field: {key}")

        if not math.isfinite(float(c[key])):
            raise ValueError(f"Invalid value: {key}")

    for side in ("bid", "ask"):
        o = c[side + "_open"]
        h = c[side + "_high"]
        l = c[side + "_low"]
        cl = c[side + "_close"]

        if h < max(o, cl, l):
            raise ValueError(f"Invalid {side} HIGH")

        if l > min(o, cl, h):
            raise ValueError(f"Invalid {side} LOW")

    if c["ask_open"] < c["bid_open"]:
        raise ValueError("Negative spread")

    return True


def simulate_trade(
    candles,
    side,
    sl,
    tp,
    max_spread_pips=3.0,
    commission_pips=0.0,
    slippage_pips=0.0,
    max_bars=48
):
    if side not in ("BUY", "SELL"):
        raise ValueError("Side must be BUY or SELL")

    if len(candles) < 1:
        raise ValueError("No candles")

    if max_bars < 1:
        raise ValueError("max_bars must be positive")

    if commission_pips < 0 or slippage_pips < 0:
        raise ValueError("Costs cannot be negative")

    for c in candles:
        validate_candle(c)

    first = candles[0]

    spread = (
        first["ask_open"] - first["bid_open"]
    ) / PIP

    if spread > max_spread_pips:
        return {
            "status": "REJECTED",
            "reason": "SPREAD_TOO_HIGH",
            "spread": spread
        }

    if side == "BUY":
        entry = first["ask_open"]

        if not sl < entry < tp:
            raise ValueError("Invalid BUY levels")

    else:
        entry = first["bid_open"]

        if not tp < entry < sl:
            raise ValueError("Invalid SELL levels")

    last = min(len(candles), max_bars)

    for i in range(last):
        c = candles[i]

        # Reject incomplete or discontinuous market history.
        if i > 0:
            expected_ts = candles[i-1]["ts"] + M15_MS
            if c["ts"] != expected_ts:
                return {
                    "status": "REJECTED",
                    "reason": "DATA_GAP",
                    "previous_ts": candles[i-1]["ts"],
                    "current_ts": c["ts"],
                    "bars_checked": i
                }

        if side == "BUY":
            stop_hit = c["bid_low"] <= sl
            target_hit = c["bid_high"] >= tp

            if i > 0 and c["bid_open"] <= sl:
                exit_price = c["bid_open"]
                reason = "GAP_STOP"

            elif stop_hit and target_hit:
                exit_price = sl
                reason = "STOP_AMBIGUOUS"

            elif stop_hit:
                exit_price = sl
                reason = "STOP"

            elif target_hit:
                exit_price = tp
                reason = "TARGET"

            else:
                continue

            gross = (exit_price - entry) / PIP

        else:
            stop_hit = c["ask_high"] >= sl
            target_hit = c["ask_low"] <= tp

            if i > 0 and c["ask_open"] >= sl:
                exit_price = c["ask_open"]
                reason = "GAP_STOP"

            elif stop_hit and target_hit:
                exit_price = sl
                reason = "STOP_AMBIGUOUS"

            elif stop_hit:
                exit_price = sl
                reason = "STOP"

            elif target_hit:
                exit_price = tp
                reason = "TARGET"

            else:
                continue

            gross = (entry - exit_price) / PIP

        costs = commission_pips + slippage_pips

        return {
            "status": "CLOSED",
            "side": side,
            "entry": entry,
            "exit": exit_price,
            "reason": reason,
            "bars": i + 1,
            "gross_pips": gross,
            "costs_pips": costs,
            "net_pips": gross - costs
        }

    # Require the complete trading horizon before TIME exit.
    if last < max_bars:
        return {
            "status": "INCOMPLETE",
            "side": side,
            "reason": "INSUFFICIENT_HORIZON",
            "bars": last,
            "required_bars": max_bars
        }

    c = candles[max_bars - 1]

    if side == "BUY":
        exit_price = c["bid_close"]
        gross = (exit_price - entry) / PIP
    else:
        exit_price = c["ask_close"]
        gross = (entry - exit_price) / PIP

    costs = commission_pips + slippage_pips

    return {
        "status": "CLOSED",
        "side": side,
        "entry": entry,
        "exit": exit_price,
        "reason": "TIME",
        "bars": max_bars,
        "gross_pips": gross,
        "costs_pips": costs,
        "net_pips": gross - costs
    }

def candle(ts, bo, bh, bl, bc, ao, ah, al, ac):
    return {
        "ts": ts,
        "bid_open": bo,
        "bid_high": bh,
        "bid_low": bl,
        "bid_close": bc,
        "ask_open": ao,
        "ask_high": ah,
        "ask_low": al,
        "ask_close": ac
    }


def test(name, result, expected):
    ok = result["reason"] == expected
    print(name, "PASS" if ok else "FAIL", result)
    if not ok:
        raise AssertionError(name)


def run_tests():
    # BUY stop
    x = candle(0, 1.1000, 1.1010, 1.0980, 1.0990,
               1.1002, 1.1012, 1.0982, 1.0992)
    r = simulate_trade([x], "BUY", 1.0990, 1.1030)
    test("BUY STOP", r, "STOP")

    # BUY target
    x = candle(0, 1.1000, 1.1040, 1.0995, 1.1030,
               1.1002, 1.1042, 1.0997, 1.1032)
    r = simulate_trade([x], "BUY", 1.0980, 1.1030)
    test("BUY TARGET", r, "TARGET")

    # SELL stop
    x = candle(0, 1.1000, 1.1020, 1.0990, 1.1010,
               1.1002, 1.1022, 1.0992, 1.1012)
    r = simulate_trade([x], "SELL", 1.1010, 1.0970)
    test("SELL STOP", r, "STOP")

    # SELL target
    x = candle(0, 1.1000, 1.1005, 1.0960, 1.0970,
               1.1002, 1.1007, 1.0962, 1.0972)
    r = simulate_trade([x], "SELL", 1.1020, 1.0970)
    test("SELL TARGET", r, "TARGET")

    # Spread rejection
    x = candle(0, 1.1000, 1.1010, 1.0990, 1.1000,
               1.1005, 1.1015, 1.0995, 1.1005)
    r = simulate_trade([x], "BUY", 1.0980, 1.1030)
    assert r["reason"] == "SPREAD_TOO_HIGH"
    print("SPREAD FILTER PASS")

    # Ambiguous candle: stop first
    x = candle(0, 1.1000, 1.1040, 1.0970, 1.1010,
               1.1002, 1.1042, 1.0972, 1.1012)
    r = simulate_trade([x], "BUY", 1.0980, 1.1030)
    test("AMBIGUOUS STOP FIRST", r, "STOP_AMBIGUOUS")

    # Gap stop
    x1 = candle(0, 1.1000, 1.1010, 1.0990, 1.1000,
                1.1002, 1.1012, 1.0992, 1.1002)
    x2 = candle(M15_MS, 1.0970, 1.0980, 1.0960, 1.0975,
                1.0972, 1.0982, 1.0962, 1.0977)
    r = simulate_trade([x1, x2], "BUY", 1.0980, 1.1040)
    test("GAP STOP", r, "GAP_STOP")

    # Commission and slippage
    x = candle(0, 1.1000, 1.1040, 1.0995, 1.1030,
               1.1002, 1.1042, 1.0997, 1.1032)
    r = simulate_trade(
        [x], "BUY", 1.0980, 1.1030,
        commission_pips=0.7,
        slippage_pips=0.3
    )
    assert abs(r["net_pips"] - (r["gross_pips"] - 1.0)) < 0.0001
    print("COST CALCULATION PASS")

    # Reject discontinuous history
    x1 = candle(0, 1.1000, 1.1010, 1.0990, 1.1000,
                1.1002, 1.1012, 1.0992, 1.1002)
    x2 = candle(2 * M15_MS, 1.1000, 1.1010, 1.0990, 1.1000,
                1.1002, 1.1012, 1.0992, 1.1002)

    r = simulate_trade([x1, x2], "BUY", 1.0980, 1.1030)
    assert r["reason"] == "DATA_GAP"
    print("DATA GAP FILTER PASS", r)

    # Incomplete history
    short = [
        candle(i * M15_MS, 1.1000, 1.1005, 1.0995, 1.1000,
               1.1002, 1.1007, 1.0997, 1.1002)
        for i in range(10)
    ]

    r = simulate_trade(short, "BUY", 1.0980, 1.1050)
    assert r["status"] == "INCOMPLETE"
    assert r["reason"] == "INSUFFICIENT_HORIZON"
    assert "net_pips" not in r
    print("INCOMPLETE HORIZON PASS", r)

    # Complete 48-bar history
    full = [
        candle(i * M15_MS, 1.1000, 1.1005, 1.0995, 1.1000,
               1.1002, 1.1007, 1.0997, 1.1002)
        for i in range(48)
    ]

    r = simulate_trade(full, "BUY", 1.0980, 1.1050)
    assert r["status"] == "CLOSED"
    assert r["reason"] == "TIME"
    assert r["bars"] == 48
    print("FULL 48-BAR HORIZON PASS", r)

    print("\nALL EXECUTION ENGINE V3.2 TESTS PASSED")


if __name__ == "__main__":
    run_tests()
