import csv
import glob
import os
from datetime import datetime, timezone

BASE = "history"
SYMBOLS = ["eurusd", "gbpusd"]

def load_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))

def dt(timestamp):
    return datetime.fromtimestamp(
        int(timestamp) / 1000,
        timezone.utc
    ).strftime("%Y-%m-%d %H:%M")

def percentile(values, p):
    values = sorted(values)
    if not values:
        return 0
    index = int((len(values) - 1) * p)
    return values[index]

def process(symbol):
    bid_files = glob.glob(
        f"{BASE}/{symbol}-m15-bid-2024*.csv"
    )
    ask_files = glob.glob(
        f"{BASE}/{symbol}-m15-ask-2y.csv"
    )

    if not bid_files or not ask_files:
        print("ERROR: Missing data for", symbol)
        return

    bid = load_csv(bid_files[0])
    ask = load_csv(ask_files[0])

    if len(bid) != len(ask):
        print("ERROR: Different row counts")
        return

    data = []
    spreads = []

    for b, a in zip(bid, ask):
        if b["timestamp"] != a["timestamp"]:
            print("ERROR: Timestamp mismatch")
            return

        row = {"timestamp": int(b["timestamp"])}

        for field in ["open", "high", "low", "close"]:
            bp = float(b[field])
            ap = float(a[field])
            spread = (ap - bp) * 10000

            if spread < 0:
                print("ERROR: Negative spread")
                return

            row["bid_" + field] = bp
            row["ask_" + field] = ap
            row["spread_" + field] = spread
            spreads.append(spread)

        data.append(row)

    n = len(data)
    train_end = int(n * 0.60)
    valid_end = int(n * 0.80)

    train = data[:train_end]
    valid = data[train_end:valid_end]
    test = data[valid_end:]

    print("\n================================")
    print("SYMBOL:", symbol.upper())
    print("================================")
    print("Total candles:", n)
    print("First candle:", dt(data[0]["timestamp"]))
    print("Last candle:", dt(data[-1]["timestamp"]))

    print("\nDATA SPLIT")
    print(
        "Development:",
        len(train),
        dt(train[0]["timestamp"]),
        "to",
        dt(train[-1]["timestamp"])
    )
    print(
        "Validation:",
        len(valid),
        dt(valid[0]["timestamp"]),
        "to",
        dt(valid[-1]["timestamp"])
    )
    print(
        "Final test:",
        len(test),
        dt(test[0]["timestamp"]),
        "to",
        dt(test[-1]["timestamp"])
    )

    print("\nSPREAD CHECK")
    print("Median:", round(percentile(spreads, 0.50), 2))
    print("P90:", round(percentile(spreads, 0.90), 2))
    print("P95:", round(percentile(spreads, 0.95), 2))
    print("Maximum:", round(max(spreads), 2))

    print("\nAlignment: OK")
    print("Negative spreads: 0")
    print("Backtest engine data preparation: READY")

for symbol in SYMBOLS:
    process(symbol)

print("\nDATA PREPARATION FINISHED")
