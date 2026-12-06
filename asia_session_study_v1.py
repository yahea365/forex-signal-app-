import csv
from datetime import datetime, timezone
from collections import defaultdict
from statistics import median

FILES = {
    "EURUSD": "history/eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
    "GBPUSD": "history/gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv"
}

PIP = 0.0001

def load_data(path):
    data = {}
    with open(path) as f:
        for r in csv.DictReader(f):
            ts = int(r["timestamp"])
            data[ts] = {
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"])
            }
    return data

def analyze(symbol, data):
    days = defaultdict(dict)

    for ts, candle in data.items():
        dt = datetime.fromtimestamp(ts / 1000, timezone.utc)

        if dt.weekday() >= 5:
            continue

        key = dt.strftime("%Y-%m-%d")
        minute = dt.hour * 60 + dt.minute
        days[key][minute] = candle

    results = {
        4: defaultdict(list),
        8: defaultdict(list),
        12: defaultdict(list)
    }

    for day, candles in days.items():
        # دو ساعت ابتدایی آسیا: 00:00 تا 02:00 UTC
        asia = [candles.get(m) for m in range(0, 120, 15)]

        if any(c is None for c in asia):
            continue

        asia_open = asia[0]["open"]
        asia_close = asia[-1]["close"]
        asia_move = (asia_close - asia_open) / PIP

        asia_high = max(c["high"] for c in asia)
        asia_low = min(c["low"] for c in asia)
        asia_range = (asia_high - asia_low) / PIP

        if asia_move >= 2:
            bias = "UP"
        elif asia_move <= -2:
            bias = "DOWN"
        else:
            bias = "FLAT"

        for hours in (4, 8, 12):
            start = 120
            end = start + hours * 60

            future_start = candles.get(start)
            future_end = candles.get(end - 15)

            if future_start is None or future_end is None:
                continue

            future_move = (
                future_end["close"] - future_start["open"]
            ) / PIP

            if future_move >= 2:
                outcome = "UP"
            elif future_move <= -2:
                outcome = "DOWN"
            else:
                outcome = "FLAT"

            results[hours][bias].append({
                "move": future_move,
                "outcome": outcome,
                "asia_move": asia_move,
                "asia_range": asia_range
            })

    print("\n==========", symbol, "==========")

    for hours in (4, 8, 12):
        print(f"\n--- حرکت {hours} ساعت بعد از 02:00 UTC ---")

        for bias in ("UP", "DOWN", "FLAT"):
            rows = results[hours][bias]
            if not rows:
                continue

            directional = [r for r in rows if bias in ("UP", "DOWN")]
            correct = sum(
                r["outcome"] == bias for r in directional
            )

            accuracy = (
                100 * correct / len(directional)
                if directional else 0
            )

            moves = [r["move"] for r in rows]

            print(
                f"آسیا {bias}: تعداد={len(rows)} | "
                f"هم‌جهتی={accuracy:.1f}% | "
                f"میانگین حرکت بعدی={sum(moves)/len(moves):.2f} پیپ | "
                f"میانه حرکت={median(moves):.2f} پیپ"
            )

    print("\n--- قدرت حرکت آسیا ---")
    for bias in ("UP", "DOWN", "FLAT"):
        rows = results[8][bias]
        if rows:
            print(
                bias,
                "تعداد:", len(rows),
                "میانه دامنه آسیا:",
                round(median(r["asia_range"] for r in rows), 2),
                "پیپ"
            )

for symbol, path in FILES.items():
    analyze(symbol, load_data(path))
