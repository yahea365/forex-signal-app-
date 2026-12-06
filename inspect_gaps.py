import csv, glob
from datetime import datetime, timezone

for symbol in ["eurusd", "gbpusd"]:
    fpath = glob.glob(
        f"history/{symbol}-m15-bid-2024*.csv"
    )[0]

    with open(fpath, newline="") as f:
        rows = list(csv.DictReader(f))

    times = [int(r["timestamp"]) for r in rows]

    gaps = [
        (a, b, (b-a)//60000)
        for a,b in zip(times,times[1:])
        if b-a > 900000
    ]

    print("\n========", symbol.upper(), "========")
    print("Total gaps:", len(gaps))

    for a,b,minutes in sorted(
        gaps, key=lambda x:x[2], reverse=True
    )[:15]:
        start = datetime.fromtimestamp(
            a/1000, timezone.utc
        )
        end = datetime.fromtimestamp(
            b/1000, timezone.utc
        )
        print(
            start.strftime("%Y-%m-%d %H:%M"),
            "to",
            end.strftime("%Y-%m-%d %H:%M"),
            "| minutes:", minutes
        )
