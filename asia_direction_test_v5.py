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
                "close": float(r["close"])
            }

    days = defaultdict(dict)

    for ts, c in data.items():
        dt = datetime.fromtimestamp(ts/1000, timezone.utc)
        if dt.weekday() < 5:
            days[dt.strftime("%Y-%m-%d")][dt.hour*60+dt.minute] = c

    print("\n==========", symbol, "==========")

    for period, start, end in [
        ("A", "2024-12-01", "2025-12-01"),
        ("B", "2025-12-01", "2026-12-05")
    ]:
        print("\nPERIOD", period)

        for direction_name, direction in [
            ("ASIA BUY", 1),
            ("ASIA SELL", -1)
        ]:
            print("\n", direction_name)

            for hours in (4, 8, 12):
                moves = []

                for day, candles in days.items():
                    if not start <= day < end:
                        continue

                    asia = [candles.get(m) for m in range(0,120,15)]

                    if any(c is None for c in asia):
                        continue

                    net = (
                        asia[-1]["close"] - asia[0]["open"]
                    ) / PIP

                    if not 5 <= abs(net) < 10:
                        continue

                    if (1 if net > 0 else -1) != direction:
                        continue

                    a = candles.get(120)
                    b = candles.get(120 + hours*60 - 15)

                    if a is None or b is None:
                        continue

                    move = (b["close"] - a["open"]) / PIP
                    moves.append(move * direction)

                if not moves:
                    print(hours, "ساعت: نمونه کافی نیست")
                    continue

                n = len(moves)

                print(
                    f"{hours}h | n={n} | "
                    f"هم‌جهت={100*sum(x>0 for x in moves)/n:.1f}% | "
                    f"بیشتر از 2 پیپ={100*sum(x>2 for x in moves)/n:.1f}% | "
                    f"میانگین={sum(moves)/n:.2f} | "
                    f"میانه={sorted(moves)[n//2]:.2f}"
                )
