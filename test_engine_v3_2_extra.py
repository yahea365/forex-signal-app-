from execution_engine_v3_2 import (
    candle, simulate_trade, M15_MS
)

def make_history(n, hit_at=None, side="BUY", gap_at=None):
    data = []

    for i in range(n):
        ts = i * M15_MS

        if gap_at is not None and i >= gap_at:
            ts += M15_MS

        bo, bh, bl, bc = 1.1000, 1.1005, 1.0995, 1.1000
        ao, ah, al, ac = 1.1002, 1.1007, 1.0997, 1.1002

        if hit_at == i and side == "BUY":
            bh = 1.1060
            ah = 1.1062

        if hit_at == i and side == "SELL":
            al = 1.0940
            bl = 1.0938

        data.append(
            candle(ts, bo, bh, bl, bc, ao, ah, al, ac)
        )

    return data


# 1. Incomplete 47 bars BUY and SELL
for side in ("BUY", "SELL"):
    data = make_history(47, side=side)
    sl = 1.0900 if side == "BUY" else 1.1100
    tp = 1.1100 if side == "BUY" else 1.0900

    r = simulate_trade(data, side, sl, tp)
    assert r["status"] == "INCOMPLETE"
    assert "net_pips" not in r

print("47 BAR BUY/SELL INCOMPLETE: PASS")


# 2. More than 48 bars: candle 49 must not affect trade
for side in ("BUY", "SELL"):
    data = make_history(50, hit_at=48, side=side)
    sl = 1.0900 if side == "BUY" else 1.1100
    tp = 1.1100 if side == "BUY" else 1.0900

    r = simulate_trade(data, side, sl, tp)
    assert r["status"] == "CLOSED"
    assert r["reason"] == "TIME"
    assert r["bars"] == 48

print("50 BAR LIMIT: PASS")


# 3. Target hit exactly on bar 48
for side in ("BUY", "SELL"):
    data = make_history(48, hit_at=47, side=side)
    sl = 1.0900 if side == "BUY" else 1.1100
    tp = 1.1050 if side == "BUY" else 1.0950

    r = simulate_trade(data, side, sl, tp)
    assert r["status"] == "CLOSED"
    assert r["reason"] == "TARGET"
    assert r["bars"] == 48

print("TARGET ON BAR 48 BUY/SELL: PASS")


# 4. Gap inside the trading horizon
data = make_history(48, gap_at=20)

r = simulate_trade(data, "BUY", 1.0900, 1.1100)
assert r["status"] == "REJECTED"
assert r["reason"] == "DATA_GAP"

print("INTERNAL DATA GAP: PASS")


print("\nALL EXTRA V3.2 TESTS PASSED")
