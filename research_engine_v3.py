import csv
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone
import math

ROOT = Path("history")
M15 = 15 * 60 * 1000
PIP = 0.0001

FILES = {
    "EURUSD": (
        "eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
        "eurusd-m15-ask-2y.csv"
    ),
    "GBPUSD": (
        "gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv",
        "gbpusd-m15-ask-2y.csv"
    )
}

def load_file(path):
    result = {}

    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            ts = int(r["timestamp"])
            values = {
                k: float(r[k])
                for k in ("open", "high", "low", "close")
            }

            if not all(math.isfinite(v) for v in values.values()):
                raise ValueError(f"Non-finite price: {path} {ts}")

            if values["high"] < max(
                values["open"], values["close"], values["low"]
            ):
                raise ValueError(f"Invalid HIGH: {path} {ts}")

            if values["low"] > min(
                values["open"], values["close"], values["high"]
            ):
                raise ValueError(f"Invalid LOW: {path} {ts}")

            if ts in result:
                raise ValueError(f"Duplicate timestamp: {path} {ts}")

            result[ts] = values

    return result

def dt(ts):
    return datetime.fromtimestamp(
        ts / 1000, timezone.utc
    ).strftime("%Y-%m-%d %H:%M UTC")

def percentile(values, p):
    x = sorted(values)
    if not x:
        return 0
    return x[int((len(x)-1)*p)]

def load_pair(symbol, bid_name, ask_name):
    bid = load_file(ROOT / bid_name)
    ask = load_file(ROOT / ask_name)

    if set(bid) != set(ask):
        missing = len(set(bid) - set(ask))
        extra = len(set(ask) - set(bid))
        raise ValueError(
            f"{symbol}: BID/ASK mismatch missing={missing} extra={extra}"
        )

    rows = []
    spreads = []

    for ts in sorted(bid):
        b = bid[ts]
        a = ask[ts]

        row = {"ts": ts}

        for k in ("open", "high", "low", "close"):
            spread = (a[k] - b[k]) / PIP

            if spread < -0.0001:
                raise ValueError(
                    f"{symbol}: negative {k} spread at {dt(ts)}"
                )

            row["bid_" + k] = b[k]
            row["ask_" + k] = a[k]
            row["spread_" + k] = spread

        spreads.append(row["spread_open"])
        rows.append(row)

    gaps = []
    for i in range(1, len(rows)):
        delta = rows[i]["ts"] - rows[i-1]["ts"]
        if delta != M15:
            gaps.append((rows[i-1]["ts"], rows[i]["ts"], delta))

    print("\n" + "=" * 55)
    print(symbol, "DATA AUDIT")
    print("=" * 55)
    print("BID rows:", len(bid))
    print("ASK rows:", len(ask))
    print("First:", dt(rows[0]["ts"]))
    print("Last: ", dt(rows[-1]["ts"]))
    print("Timestamp alignment: PASS")
    print("Duplicate timestamps: 0")
    print("Invalid OHLC: 0")
    print("Negative spread: 0")
    print("Time gaps:", len(gaps))

    print("\nSpread at candle OPEN (pips)")
    print("Median:", round(percentile(spreads, .50), 2))
    print("P90:", round(percentile(spreads, .90), 2))
    print("P95:", round(percentile(spreads, .95), 2))
    print("P99:", round(percentile(spreads, .99), 2))
    print("Maximum:", round(max(spreads), 2))

    return rows

def aggregate(rows, minutes):
    width = minutes * 60 * 1000
    expected = minutes // 15
    groups = defaultdict(list)

    for row in rows:
        start = (row["ts"] // width) * width
        groups[start].append(row)

    result = []

    for start, group in sorted(groups.items()):
        group.sort(key=lambda x: x["ts"])

        if len(group) != expected:
            continue

        if any(
            group[i]["ts"] != start + i * M15
            for i in range(expected)
        ):
            continue

        bar = {"ts": start, "end": start + width}

        for side in ("bid", "ask"):
            bar[side + "_open"] = group[0][side + "_open"]
            bar[side + "_high"] = max(
                x[side + "_high"] for x in group
            )
            bar[side + "_low"] = min(
                x[side + "_low"] for x in group
            )
            bar[side + "_close"] = group[-1][side + "_close"]

        result.append(bar)

    return result

def main():
    for symbol, names in FILES.items():
        rows = load_pair(symbol, *names)

        print("\nTIMEFRAME RECONSTRUCTION")

        for minutes, label in (
            (60, "H1"),
            (240, "H4"),
            (1440, "D1")
        ):
            bars = aggregate(rows, minutes)
            print(
                label,
                "complete bars:", len(bars),
                "| first:", dt(bars[0]["ts"]) if bars else "NONE",
                "| last:", dt(bars[-1]["ts"]) if bars else "NONE"
            )

    print("\nDATA ENGINE V3: AUDIT FINISHED")
    print("No source files were modified.")
    print("No missing candles were fabricated.")

if __name__ == "__main__":
    main()
