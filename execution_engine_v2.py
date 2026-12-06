PIP = 0.0001


def validate_trade(side, entry, sl, tp):
    if side not in ("BUY", "SELL"):
        raise ValueError("Invalid side")

    if side == "BUY" and not sl < entry < tp:
        raise ValueError("Invalid BUY levels")

    if side == "SELL" and not tp < entry < sl:
        raise ValueError("Invalid SELL levels")


def simulate_trade(
    side,
    entry,
    sl,
    tp,
    candles,
    max_spread_pips=3.0,
    commission_pips=0.0,
    slippage_pips=0.0
):
    validate_trade(side, entry, sl, tp)

    if commission_pips < 0 or slippage_pips < 0:
        raise ValueError("Costs cannot be negative")

    if not candles:
        return {
            "reason": "NO_DATA",
            "exit": None,
            "gross_pips": None,
            "net_pips": None,
            "bars": 0
        }

    # Check actual spread at entry candle
    first = candles[0]
    spread = (first["ask_open"] - first["bid_open"]) / PIP

    if spread < 0:
        raise ValueError("Invalid bid/ask spread")

    if max_spread_pips is not None and spread > max_spread_pips:
        return {
            "reason": "REJECT_SPREAD",
            "exit": None,
            "spread_pips": spread,
            "gross_pips": 0.0,
            "net_pips": 0.0,
            "bars": 0
        }

    for i, c in enumerate(candles):

        if side == "BUY":
            op = c["bid_open"]
            hi = c["bid_high"]
            lo = c["bid_low"]

            if op <= sl:
                exit_price = op
                reason = "STOP_GAP"

            elif op >= tp:
                exit_price = tp
                reason = "TARGET_GAP"

            else:
                hit_sl = lo <= sl
                hit_tp = hi >= tp

                if hit_sl:
                    exit_price = sl
                    reason = "STOP"
                elif hit_tp:
                    exit_price = tp
                    reason = "TARGET"
                else:
                    continue

        else:
            op = c["ask_open"]
            hi = c["ask_high"]
            lo = c["ask_low"]

            if op >= sl:
                exit_price = op
                reason = "STOP_GAP"

            elif op <= tp:
                exit_price = tp
                reason = "TARGET_GAP"

            else:
                hit_sl = hi >= sl
                hit_tp = lo <= tp

                if hit_sl:
                    exit_price = sl
                    reason = "STOP"
                elif hit_tp:
                    exit_price = tp
                    reason = "TARGET"
                else:
                    continue

        if side == "BUY":
            gross = (exit_price - entry) / PIP
        else:
            gross = (entry - exit_price) / PIP

        net = gross - commission_pips - slippage_pips

        return {
            "reason": reason,
            "exit": exit_price,
            "spread_pips": spread,
            "gross_pips": round(gross, 3),
            "net_pips": round(net, 3),
            "bars": i + 1
        }

    return {
        "reason": "OPEN",
        "exit": None,
        "spread_pips": spread,
        "gross_pips": None,
        "net_pips": None,
        "bars": len(candles)
    }


def candle(bid_o, bid_h, bid_l, bid_c,
           ask_o, ask_h, ask_l, ask_c):
    return {
        "bid_open": bid_o,
        "bid_high": bid_h,
        "bid_low": bid_l,
        "bid_close": bid_c,
        "ask_open": ask_o,
        "ask_high": ask_h,
        "ask_low": ask_l,
        "ask_close": ask_c
    }


def test(name, result, expected):
    passed = result["reason"] == expected
    print(name, "|", "PASS" if passed else "FAIL", "|", result)

    if not passed:
        raise AssertionError(name)


# BUY stop
test(
    "BUY stop",
    simulate_trade(
        "BUY", 1.1001, 1.0990, 1.1020,
        [candle(1.1000,1.1010,1.0985,1.1000,
                1.1001,1.1011,1.0986,1.1001)]
    ),
    "STOP"
)

# BUY target
test(
    "BUY target",
    simulate_trade(
        "BUY", 1.1001, 1.0990, 1.1020,
        [candle(1.1000,1.1025,1.0995,1.1020,
                1.1001,1.1026,1.0996,1.1021)]
    ),
    "TARGET"
)

# SELL stop
test(
    "SELL stop",
    simulate_trade(
        "SELL", 1.1000, 1.1010, 1.0980,
        [candle(1.1000,1.1005,1.0990,1.1000,
                1.1001,1.1015,1.0991,1.1001)]
    ),
    "STOP"
)

# SELL target
test(
    "SELL target",
    simulate_trade(
        "SELL", 1.1000, 1.1010, 1.0980,
        [candle(1.1000,1.1005,1.0975,1.0990,
                1.1001,1.1006,1.0976,1.0991)]
    ),
    "TARGET"
)

# Spread rejection
test(
    "Spread filter",
    simulate_trade(
        "BUY", 1.1030, 1.1020, 1.1050,
        [candle(1.1000,1.1010,1.0990,1.1000,
                1.1030,1.1040,1.1020,1.1030)],
        max_spread_pips=3.0
    ),
    "REJECT_SPREAD"
)

# Gap through stop
test(
    "BUY gap stop",
    simulate_trade(
        "BUY", 1.1001, 1.0990, 1.1020,
        [candle(1.0980,1.1000,1.0970,1.0990,
                1.0981,1.1001,1.0971,1.0991)]
    ),
    "STOP_GAP"
)

print("\nALL V2 TESTS PASSED")
