import math

PIP = 0.0001
TOLERANCE = 1e-8


def validate_trade(side, entry, sl, tp):
    if side not in ("BUY", "SELL"):
        raise ValueError("Invalid side")

    values = (entry, sl, tp)

    if not all(math.isfinite(x) for x in values):
        raise ValueError("Non-finite trade price")

    if side == "BUY" and not sl < entry < tp:
        raise ValueError("Invalid BUY levels")

    if side == "SELL" and not tp < entry < sl:
        raise ValueError("Invalid SELL levels")


def validate_candle(c):
    required = (
        "bid_open", "bid_high", "bid_low", "bid_close",
        "ask_open", "ask_high", "ask_low", "ask_close"
    )

    for key in required:
        if key not in c:
            raise ValueError("Missing candle field: " + key)

        if not math.isfinite(c[key]):
            raise ValueError("Invalid candle value: " + key)

    for prefix in ("bid", "ask"):
        o = c[prefix + "_open"]
        h = c[prefix + "_high"]
        l = c[prefix + "_low"]
        cl = c[prefix + "_close"]

        if h < max(o, cl, l):
            raise ValueError("Invalid " + prefix + " high")

        if l > min(o, cl, h):
            raise ValueError("Invalid " + prefix + " low")

    spread = (c["ask_open"] - c["bid_open"]) / PIP

    if spread < 0:
        raise ValueError("Negative spread")

    # Optional timestamp consistency check
    if "bid_timestamp" in c and "ask_timestamp" in c:
        if c["bid_timestamp"] != c["ask_timestamp"]:
            raise ValueError("BID/ASK timestamp mismatch")

    return spread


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

    # Validate all candles before simulation
    spreads = [validate_candle(c) for c in candles]

    first = candles[0]

    # Entry must match executable opening quote
    expected_entry = (
        first["ask_open"] if side == "BUY"
        else first["bid_open"]
    )

    if abs(entry - expected_entry) > TOLERANCE:
        raise ValueError("Entry does not match executable quote")

    entry_spread = spreads[0]

    if max_spread_pips is not None:
        if entry_spread > max_spread_pips:
            return {
                "reason": "REJECT_SPREAD",
                "exit": None,
                "spread_pips": entry_spread,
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

                if hit_sl and hit_tp:
                    exit_price = sl
                    reason = "STOP_AMBIGUOUS"

                elif hit_sl:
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

                if hit_sl and hit_tp:
                    exit_price = sl
                    reason = "STOP_AMBIGUOUS"

                elif hit_sl:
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

        # Costs are total round-trip costs, in pips
        total_costs = commission_pips + slippage_pips
        net = gross - total_costs

        return {
            "reason": reason,
            "exit": exit_price,
            "spread_pips": round(entry_spread, 3),
            "gross_pips": round(gross, 3),
            "net_pips": round(net, 3),
            "bars": i + 1
        }

    return {
        "reason": "OPEN",
        "exit": None,
        "spread_pips": round(entry_spread, 3),
        "gross_pips": None,
        "net_pips": None,
        "bars": len(candles)
    }


def candle(bo, bh, bl, bc, ao, ah, al, ac):
    return {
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
    passed = result["reason"] == expected
    print(name, "|", "PASS" if passed else "FAIL", "|", result)

    if not passed:
        raise AssertionError(name)


def test_error(name, function):
    try:
        function()
    except ValueError as e:
        print(name, "| PASS |", str(e))
        return

    raise AssertionError(name + " should have failed")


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

# Gap stop on second candle
test(
    "BUY gap stop",
    simulate_trade(
        "BUY", 1.1001, 1.0990, 1.1020,
        [
            candle(1.1000,1.1005,1.0995,1.1002,
                   1.1001,1.1006,1.0996,1.1003),
            candle(1.0980,1.1000,1.0970,1.0990,
                   1.0981,1.1001,1.0971,1.0991)
        ]
    ),
    "STOP_GAP"
)

# Both stop and target touched: stop first
test(
    "Both SL and TP touched",
    simulate_trade(
        "BUY", 1.1001, 1.0990, 1.1020,
        [candle(1.1000,1.1030,1.0980,1.1005,
                1.1001,1.1031,1.0981,1.1006)]
    ),
    "STOP_AMBIGUOUS"
)

# Commission and slippage
result = simulate_trade(
    "BUY", 1.1001, 1.0990, 1.1020,
    [candle(1.1000,1.1025,1.0995,1.1020,
            1.1001,1.1026,1.0996,1.1021)],
    commission_pips=0.7,
    slippage_pips=0.3
)

if result["net_pips"] != 18.0:
    raise AssertionError("Cost calculation failed")

print("Commission/slippage | PASS |", result)

# Invalid entry
test_error(
    "Entry validation",
    lambda: simulate_trade(
        "BUY", 1.1010, 1.0990, 1.1020,
        [candle(1.1000,1.1010,1.0995,1.1005,
                1.1001,1.1011,1.0996,1.1006)]
    )
)

# Invalid OHLC
test_error(
    "OHLC validation",
    lambda: simulate_trade(
        "BUY", 1.1001, 1.0990, 1.1020,
        [candle(1.1000,1.0990,1.0980,1.1005,
                1.1001,1.1011,1.0996,1.1006)]
    )
)

# Timestamp mismatch
bad_time = candle(
    1.1000,1.1010,1.0990,1.1005,
    1.1001,1.1011,1.0991,1.1006
)
bad_time["bid_timestamp"] = "10:00"
bad_time["ask_timestamp"] = "10:15"

test_error(
    "Timestamp validation",
    lambda: simulate_trade(
        "BUY", 1.1001, 1.0990, 1.1020, [bad_time]
    )
)

print("\nALL V2.1 TESTS PASSED")
