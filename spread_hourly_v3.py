import csv, glob
from collections import defaultdict
from datetime import datetime, timezone

for symbol in ["eurusd", "gbpusd"]:
    bf = glob.glob(f"history/{symbol}-m15-bid-2024*.csv")[0]
    af = glob.glob(f"history/{symbol}-m15-ask-2y.csv")[0]

    def load(path):
        with open(path, newline="") as f:
            return {r["timestamp"]:r for r in csv.DictReader(f)}

    bid, ask = load(bf), load(af)
    groups = defaultdict(list)

    for t in set(bid) & set(ask):
        hour = datetime.fromtimestamp(
            int(t)/1000, timezone.utc
        ).hour
        spread = (
            float(ask[t]["close"]) -
            float(bid[t]["close"])
        ) * 10000
        groups[hour].append(spread)

    print("\n========", symbol.upper(), "UTC ========")
    for h in range(24):
        v = sorted(groups[h])
        n = len(v)
        if not n:
            continue
        print(
            f"{h:02d}:00 | "
            f"mean={sum(v)/n:.3f} | "
            f"median={v[n//2]:.3f} | "
            f"P90={v[int(n*.9)]:.3f} | "
            f"max={max(v):.3f} | "
            f"N={n}"
        )
