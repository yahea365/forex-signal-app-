import csv
from datetime import datetime, timezone
from collections import defaultdict
from statistics import median

FILES = {
    "EURUSD": "history/eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
    "GBPUSD": "history/gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv"
}

PIP = 0.0001

for symbol, path in FILES.items():
    data = {}

    with open(path) as f:
        for r in csv.DictReader(f):
            data[int(r["timestamp"])] = {
                "open": float(r["open"]),
                "close": float(r["close"])
            }

    days = defaultdict(dict)

    for ts, c in data.items():
        dt = datetime.fromtimestamp(ts/1000, timezone.utc)
        if dt.weekday() < 5:
            days[dt.strftime("%Y-%m-%d")][dt.hour*60+dt.minute] = c

    print("\n==========", symbol, "==========")

    periods = [
        ("A", "2024-12-01", "2025-12-01"),
        ("B", "2025-12-01", "2026-12-05")
    ]

    for period, start_date, end_date in periods:
        print("\nPERIOD", period)

        for low, high in [(5, 10), (10, 999999)]:
            print(f"\nAsia strength {low}-{high} pips")

            for hours in (4, 8, 12):
                aligned = []

                for day, candles in days.items():
                    if not start_date <= day < end_date:
                        continue

                    asia = [candles.get(m) for m in range(0,120,15)]

                    if any(c is None for c in asia):
                        continue

                    net = (asia[-1]["close"]-asia[0]["open"])/PIP
                    strength = abs(net)

                    if not low <= strength < high or net == 0:
                        continue

                    future_start = candles.get(120)
                    future_end = candles.get(120+hours*60-15)

                    if future_start is None or future_end is None:
                        continue

                    direction = 1 if net > 0 else -1

                    move = (
                        future_end["close"]-future_start["open"]
                    )/PIP

                    aligned.append(move * direction)

                if not aligned:
                    continue

                n = len(aligned)

                print(
                    f"{hours}h | n={n} | "
                    f"positive={100*sum(x>0 for x in aligned)/n:.1f}% | "
                    f">2p={100*sum(x>2 for x in aligned)/n:.1f}% | "
                    f">5p={100*sum(x>5 for x in aligned)/n:.1f}% | "
                    f"mean={sum(aligned)/n:.2f} | "
                    f"median={median(aligned):.2f}"
                )
