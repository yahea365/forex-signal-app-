PIP = 0.0001

def simulate_trade(side, entry, sl, tp, candles):
    """
    candles: list of bid/ask OHLC dictionaries
    entry: actual entry price
    sl/tp: price levels
    """

    if side not in ("BUY", "SELL"):
        raise ValueError("Invalid side")

    for i, c in enumerate(candles):

        if side == "BUY":
            # Long exits are executed on BID
            op = c["bid_open"]
            hi = c["bid_high"]
            lo = c["bid_low"]

            # Gap through stop
            if op <= sl:
                return {
                    "exit": op, "reason": "STOP_GAP",
                    "bars": i + 1
                }

            # Gap through target
            if op >= tp:
                return {
                    "exit": tp, "reason": "TARGET_GAP",
                    "bars": i + 1
                }

            hit_sl = lo <= sl
            hit_tp = hi >= tp

        else:
            # Short exits are executed on ASK
            op = c["ask_open"]
            hi = c["ask_high"]
            lo = c["ask_low"]

            if op >= sl:
                return {
                    "exit": op, "reason": "STOP_GAP",
                    "bars": i + 1
                }

            if op <= tp:
                return {
                    "exit": tp, "reason": "TARGET_GAP",
                    "bars": i + 1
                }

            hit_sl = hi >= sl
            hit_tp = lo <= tp

        # Conservative rule: stop first
        if hit_sl:
            return {
                "exit": sl, "reason": "STOP",
                "bars": i + 1
            }

        if hit_tp:
            return {
                "exit": tp, "reason": "TARGET",
                "bars": i + 1
            }

    return {
        "exit": None, "reason": "OPEN",
        "bars": len(candles)
    }


def profit_pips(side, entry, exit_price):
    if exit_price is None:
        return None

    if side == "BUY":
        return (exit_price - entry) / PIP

    return (entry - exit_price) / PIP


def test(name, side, entry, sl, tp, candles, expected):
    result = simulate_trade(
        side, entry, sl, tp, candles
    )

    passed = result["reason"] == expected

    print(
        name,
        "|",
        "PASS" if passed else "FAIL",
        "|",
        result
    )

    if not passed:
        raise AssertionError(name)


# Synthetic tests: no real trades or market assumptions
test(
    "BUY stop",
    "BUY", 1.1000, 1.0990, 1.1020,
    [{
        "bid_open": 1.1000,
        "bid_high": 1.1010,
        "bid_low": 1.0985,
        "ask_open": 1.1001,
        "ask_high": 1.1011,
        "ask_low": 1.0986
    }],
    "STOP"
)

test(
    "BUY target",
    "BUY", 1.1000, 1.0990, 1.1020,
    [{
        "bid_open": 1.1000,
        "bid_high": 1.1025,
        "bid_low": 1.0995,
        "ask_open": 1.1001,
        "ask_high": 1.1026,
        "ask_low": 1.0996
    }],
    "TARGET"
)

test(
    "SELL stop",
    "SELL", 1.1000, 1.1010, 1.0980,
    [{
        "bid_open": 1.1000,
        "bid_high": 1.1005,
        "bid_low": 1.0990,
        "ask_open": 1.1001,
        "ask_high": 1.1015,
        "ask_low": 1.0991
    }],
    "STOP"
)

test(
    "SELL target",
    "SELL", 1.1000, 1.1010, 1.0980,
    [{
        "bid_open": 1.1000,
        "bid_high": 1.1005,
        "bid_low": 1.0975,
        "ask_open": 1.1001,
        "ask_high": 1.1006,
        "ask_low": 1.0976
    }],
    "TARGET"
)

test(
    "Both touched: stop first",
    "BUY", 1.1000, 1.0990, 1.1010,
    [{
        "bid_open": 1.1000,
        "bid_high": 1.1020,
        "bid_low": 1.0980,
        "ask_open": 1.1001,
        "ask_high": 1.1021,
        "ask_low": 1.0981
    }],
    "STOP"
)

print("\nALL EXECUTION TESTS PASSED")
