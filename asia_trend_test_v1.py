import csv
import os
from datetime import datetime, timezone
from collections import defaultdict

BASE = "history"
FILES = {
    "EURUSD": "eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
    "GBPUSD": "gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv",
}
PIP = 0.0001
SPLIT = int(datetime(2025, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)

def load(path):
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out.append({
                "t": int(r["timestamp"]),
                "o": float(r["open"]),
                "h": float(r["high"]),
                "l": float(r["low"]),
                "c": float(r["close"])
            })
    out.sort(key=lambda x: x["t"])
    return out

def aggregate(rows, minutes):
    ms = minutes * 60 * 1000
    buckets = {}
    for r in rows:
        k = (r["t"] // ms) * ms
        if k not in buckets:
            buckets[k] = {
                "t": k, "o": r["o"], "h": r["h"],
                "l": r["l"], "c": r["c"], "n": 0
            }
        b = buckets[k]
        b["h"] = max(b["h"], r["h"])
        b["l"] = min(b["l"], r["l"])
        b["c"] = r["c"]
        b["n"] += 1
    return [
        buckets[k]
        for k in sorted(buckets)
        if buckets[k]["n"] == minutes // 15
    ]
def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2 / (period + 1)
    value = sum(values[:period]) / period
    for x in values[period:]:
        value = alpha * x + (1 - alpha) * value
    return value

def trend_at(bars, signal_ts, duration_ms):
    closed = [
        b for b in bars
        if b["t"] + duration_ms <= signal_ts
    ]
    if len(closed) < 55:
        return "UNKNOWN"

    closes = [b["c"] for b in closed]
    e20 = ema(closes, 20)
    e50 = ema(closes, 50)
    last = closes[-1]

    if last > e20 and e20 > e50:
        return "BULL"
    if last < e20 and e20 < e50:
        return "BEAR"
    return "NEUTRAL"

def report(label, records):
    print("\n", label, "| تعداد:", len(records))
    if not records:
        return

    for hours in (4, 8, 12):
        vals = [r[hours] for r in records if hours in r]
        if not vals:
            continue

        positive = sum(v > 0 for v in vals)
        over2 = sum(v > 2 for v in vals)
        ordered = sorted(vals)
        n = len(ordered)

        median = (
            ordered[n // 2] if n % 2
            else (ordered[n // 2 - 1] + ordered[n // 2]) / 2
        )

        print(
            f"{hours}h | n={n} | "
            f"هم‌جهت={positive/n*100:.1f}% | "
            f"بیشتر از 2 پیپ={over2/n*100:.1f}% | "
            f"میانگین={sum(vals)/n:.2f} | "
            f"میانه={median:.2f}"
        )
for symbol, filename in FILES.items():
    path = os.path.join(BASE, filename)

    if not os.path.exists(path):
        print("FILE MISSING:", path)
        continue

    m15 = load(path)
    h1 = aggregate(m15, 60)
    h4 = aggregate(m15, 240)

    bytime = {r["t"]: r for r in m15}
    groups = defaultdict(list)
    skipped = 0

    for day in sorted(set((r["t"] // 86400000) * 86400000 for r in m15)):
        signal = day + 2 * 60 * 60 * 1000

        asia = [bytime.get(day + i * 900000) for i in range(8)]
        entry_bar = bytime.get(signal)

        if any(x is None for x in asia) or entry_bar is None:
            skipped += 1
            continue

        net = (asia[-1]["c"] - asia[0]["o"]) / PIP

        if abs(net) < 5 or abs(net) >= 10:
            continue

        direction = 1 if net > 0 else -1

        t1 = trend_at(h1, signal, 3600000)
        t4 = trend_at(h4, signal, 14400000)

        if t1 == "UNKNOWN" or t4 == "UNKNOWN":
            continue

        period = "A" if signal < SPLIT else "B"
        side = "BUY" if direction == 1 else "SELL"
        combo = f"{side} | H1={t1} | H4={t4}"

        rec = {}

        for hours in (4, 8, 12):
            end_ts = signal + hours * 3600000 - 900000
            future = bytime.get(end_ts)

            if future:
                rec[hours] = direction * (
                    future["c"] - entry_bar["o"]
                ) / PIP

        if rec:
            groups[(period, combo)].append(rec)
            groups[(period, "ALL ASIA 5-10")].append(rec)

    print("\n" + "=" * 60)
    print(
        symbol,
        "| M15:", len(m15),
        "| H1:", len(h1),
        "| H4:", len(h4),
        "| روزهای ناقص:", skipped
    )

    for period in ("A", "B"):
        for key in sorted(k for k in groups if k[0] == period):
            report(period + " | " + key[1], groups[key])

print("\nآزمایش تمام شد.")
