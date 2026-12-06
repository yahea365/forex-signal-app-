import csv
from datetime import datetime, timezone
from collections import defaultdict
from statistics import median

FILES = {
    "EURUSD": "history/eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
    "GBPUSD": "history/gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv"
}

PIP = 0.0001

def load(path):
    data = {}
    with open(path) as f:
        for r in csv.DictReader(f):
            data[int(r["timestamp"])] = {
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"])
            }
    return data

def analyze(symbol, data):
    days = defaultdict(dict)

    for ts, c in data.items():
        dt = datetime.fromtimestamp(ts / 1000, timezone.utc)
        if dt.weekday() < 5:
            days[dt.strftime("%Y-%m-%d")][dt.hour*60+dt.minute] = c

    buckets = {
        "<2": [],
        "2-5": [],
        "5-10": [],
        "10+": []
    }

    for day, candles in days.items():
        asia = [candles.get(m) for m in range(0, 120, 15)]
        if any(c is None for c in asia):
            continue

        op = asia[0]["open"]
        cl = asia[-1]["close"]
        net = (cl-op)/PIP

        high = max(c["high"] for c in asia)
        low = min(c["low"] for c in asia)
        rng = (high-low)/PIP

        strength = abs(net)

        if strength < 2:
            bucket = "<2"
        elif strength < 5:
            bucket = "2-5"
        elif strength < 10:
            bucket = "5-10"
        else:
            bucket = "10+"

        direction = 1 if net > 0 else -1 if net < 0 else 0

        for hours in (4, 8, 12):
            end = 120 + hours*60
            future_start = candles.get(120)
            future_end = candles.get(end-15)

            if future_start is None or future_end is None:
                continue

            move = (
                future_end["close"]-future_start["open"]
            )/PIP

            buckets[bucket].append({
                "hours": hours,
                "move": move,
                "direction": direction,
                "range": rng,
                "efficiency": strength/rng if rng else 0
            })

    print("\n==========", symbol, "==========")

    for bucket, rows in buckets.items():
        print("\nقدرت حرکت آسیا:", bucket, "پیپ")

        for hours in (4, 8, 12):
            selected = [
                r for r in rows
                if r["hours"] == hours and r["direction"] != 0
            ]

            if not selected:
                continue

            correct = sum(
                1 for r in selected
                if r["move"] * r["direction"] > 2
            )

            accuracy = 100*correct/len(selected)

            print(
                f"{hours} ساعت | تعداد={len(selected)} | "
                f"ادامه جهت آسیا={accuracy:.1f}% | "
                f"میانه حرکت={median(r['move'] for r in selected):.2f} پیپ | "
                f"میانه دامنه آسیا={median(r['range'] for r in selected):.2f} | "
                f"میانه کارایی حرکت={median(r['efficiency'] for r in selected):.2f}"
            )

for symbol, path in FILES.items():
    analyze(symbol, load(path))
