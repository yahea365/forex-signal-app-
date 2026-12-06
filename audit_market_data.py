import csv
import os
from collections import Counter
from datetime import datetime, timezone

files = {
    "EURUSD": "history/eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
    "GBPUSD": "history/gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv",
}

for symbol, path in files.items():
    print("\n" + "=" * 45)
    print(symbol)

    if not os.path.exists(path):
        print("FILE NOT FOUND:", path)
        continue

    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))

    timestamps = sorted(int(r["timestamp"]) for r in rows)
    counts = Counter(timestamps)

    duplicates = sum(v - 1 for v in counts.values() if v > 1)
    unique = sorted(counts)

    gaps = Counter()
    for a, b in zip(unique, unique[1:]):
        diff = b - a
        if diff > 900000:
            gaps[diff] += 1

    print("Total rows:", len(rows))
    print("Unique timestamps:", len(unique))
    print("Duplicate rows:", duplicates)
    print("Gaps greater than 15m:", sum(gaps.values()))

    if unique:
        first = datetime.fromtimestamp(
            unique[0] / 1000, timezone.utc
        )
        last = datetime.fromtimestamp(
            unique[-1] / 1000, timezone.utc
        )
        print("First UTC:", first)
        print("Last UTC:", last)

    print("Largest gaps:")
    for gap, count in gaps.most_common(5):
        print(f"{gap / 3600000:.2f} hours | {count} times")

print("\nAudit completed.")
