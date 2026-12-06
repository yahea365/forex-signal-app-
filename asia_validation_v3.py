import csv
from datetime import datetime, timezone
from collections import defaultdict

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
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"])
            }

    days = defaultdict(dict)

    for ts, c in data.items():
        dt = datetime.fromtimestamp(ts/1000, timezone.utc)
        if dt.weekday() < 5:
            days[dt.strftime("%Y-%m-%d")][dt.hour*60+dt.minute] = c

    print("\n==========", symbol, "==========")

    for period, start_date, end_date in [
        ("PERIOD A", "2024-12-01", "2025-12-01"),
        ("PERIOD B", "2025-12-01", "2026-12-05")
    ]:
        print("\n", period)

        for bucket_name, low_limit, high_limit in [
            ("2-5", 2, 5),
            ("5-10", 5, 10),
            ("10+", 10, 999999)
        ]:
            for hours in (4, 8, 12):
                total = 0
                continued = 0
                moves = []

                for day, candles in days.items():
                    if not (start_date <= day < end_date):
                        continue

                    asia = [candles.get(m) for m in range(0,120,15)]
                    if any(c is None for c in asia):
                        continue

                    net = (asia[-1]["close"]-asia[0]["open"])/PIP
                    strength = abs(net)

                    if not (low_limit <= strength < high_limit):
                        continue

                    direction = 1 if net > 0 else -1
                    if direction == 0:
                        continue

                    future_start = candles.get(120)
                    future_end = candles.get(120+hours*60-15)

                    if future_start is None or future_end is None:
                        continue

                    move = (
                        future_end["close"]-future_start["open"]
                    )/PIP

                    total += 1
                    moves.append(move)

                    if move*direction > 2:
                        continued += 1

                rate = 100*continued/total if total else 0
                avg = sum(moves)/len(moves) if moves else 0

                print(
                    bucket_name,
                    f"{hours}h",
                    f"n={total}",
                    f"continuation={rate:.1f}%",
                    f"avg_move={avg:.2f} pips"
                )
