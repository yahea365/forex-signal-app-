import csv
from collections import Counter
from datetime import datetime, timezone

files = [
    "history/eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
    "history/gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv"
]

for path in files:
    print("\n======", path, "======")

    with open(path) as f:
        ts = [int(r["timestamp"]) for r in csv.DictReader(f)]

    gaps = []
    for a, b in zip(ts, ts[1:]):
        if b-a != 900000:
            gaps.append((a, b, (b-a)//60000))

    counts = Counter(g[2] for g in gaps)

    print("Total gaps:", len(gaps))
    print("Gap durations (minutes):", dict(sorted(counts.items())))
    print("Largest gaps:")

    for a, b, minutes in sorted(gaps, key=lambda x:x[2], reverse=True)[:12]:
        d1 = datetime.fromtimestamp(a/1000, timezone.utc)
        d2 = datetime.fromtimestamp(b/1000, timezone.utc)
        print(d1, "to", d2, "|", minutes, "minutes")

