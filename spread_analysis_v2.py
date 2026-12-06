import csv, glob
from datetime import datetime, timezone
from collections import defaultdict

for symbol in ["eurusd", "gbpusd"]:
    bidfile = glob.glob(f"history/{symbol}-m15-bid-2024*.csv")
    askfile = glob.glob(f"history/{symbol}-m15-ask-2y.csv")

    if not bidfile or not askfile:
        print("Missing files:", symbol)
        continue

    def load(path):
        with open(path, newline="") as f:
            return {r["timestamp"]: r for r in csv.DictReader(f)}

    bid = load(bidfile[0])
    ask = load(askfile[0])

    groups = defaultdict(list)

    for t in sorted(set(bid) & set(ask)):
        dt = datetime.fromtimestamp(int(t)/1000, timezone.utc)
        spread = (
            float(ask[t]["close"]) -
            float(bid[t]["close"])
        ) * 10000

        h = dt.hour

        if 0 <= h < 7:
            session = "Asia"
        elif 7 <= h < 12:
            session = "London"
        elif 12 <= h < 17:
            session = "London-NY"
        elif 17 <= h < 21:
            session = "NewYork"
        else:
            session = "Late"

        groups[session].append(spread)

    print("\n==========", symbol.upper(), "==========")

    for name in ["Asia", "London", "London-NY", "NewYork", "Late"]:
        values = sorted(groups[name])
        if not values:
            continue

        n = len(values)
        print(
            name,
            "count:", n,
            "mean:", round(sum(values)/n, 3),
            "median:", round(values[n//2], 3),
            "p90:", round(values[int(n*.9)], 3),
            "max:", round(max(values), 3)
        )
