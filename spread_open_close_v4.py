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
    groups = defaultdict(lambda: {"open": [], "close": []})

    for t in set(bid) & set(ask):
        hour = datetime.fromtimestamp(
            int(t)/1000, timezone.utc
        ).hour

        for field in ["open", "close"]:
            spread = (
                float(ask[t][field]) -
                float(bid[t][field])
            ) * 10000
            groups[hour][field].append(spread)

    print("\n========", symbol.upper(), "========")

    for h in range(24):
        op = sorted(groups[h]["open"])
        cl = sorted(groups[h]["close"])
        if not op:
            continue

        print(
            f"{h:02d}:00 | "
            f"OPEN mean={sum(op)/len(op):.3f} "
            f"P90={op[int(len(op)*.9)]:.3f} | "
            f"CLOSE mean={sum(cl)/len(cl):.3f} "
            f"P90={cl[int(len(cl)*.9)]:.3f}"
        )
