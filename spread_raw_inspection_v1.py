from research_engine_v3 import load_pair
from datetime import datetime, timezone, timedelta

FILES = {
    "EURUSD": (
        "eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
        "eurusd-m15-ask-2y.csv",
    ),
    "GBPUSD": (
        "gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv",
        "gbpusd-m15-ask-2y.csv",
    ),
}

CASES = {
    "EURUSD": [
        "2024-12-24 22:00",
        "2025-12-25 07:30",
        "2025-01-01 12:00",
        "2025-05-01 21:00",
    ],
    "GBPUSD": [
        "2024-12-24 22:00",
        "2025-12-25 00:00",
        "2025-05-01 21:00",
        "2025-04-09 21:00",
    ],
}

def fmt(value):
    return f"{value:.5f}"

for symbol, (bid, ask) in FILES.items():

    rows = load_pair(symbol, bid, ask)

    print("\n" + "=" * 100)
    print(symbol, "RAW BID/ASK INSPECTION")
    print("=" * 100)

    for case in CASES[symbol]:

        center = datetime.strptime(
            case, "%Y-%m-%d %H:%M"
        ).replace(tzinfo=timezone.utc)

        start = center - timedelta(minutes=45)
        end = center + timedelta(minutes=60)

        print("\nCASE:", case, "UTC")
        print("-" * 100)

        selected = []

        for r in rows:
            dt = datetime.fromtimestamp(
                r["ts"] / 1000,
                timezone.utc
            )

            if start <= dt <= end:
                selected.append((dt, r))

        for dt, r in selected:

            spreads = {
                "O": (r["ask_open"] - r["bid_open"]) * 10000,
                "C": (r["ask_close"] - r["bid_close"]) * 10000,
                "H": (r["ask_high"] - r["bid_high"]) * 10000,
                "L": (r["ask_low"] - r["bid_low"]) * 10000,
            }

            print(
                dt.strftime("%Y-%m-%d %H:%M"),
                "| BID O/H/L/C:",
                fmt(r["bid_open"]),
                fmt(r["bid_high"]),
                fmt(r["bid_low"]),
                fmt(r["bid_close"]),
                "| ASK O/H/L/C:",
                fmt(r["ask_open"]),
                fmt(r["ask_high"]),
                fmt(r["ask_low"]),
                fmt(r["ask_close"]),
                "| SPREAD O/C/H/L:",
                " ".join(
                    f"{spreads[k]:.2f}"
                    for k in ("O", "C", "H", "L")
                ),
            )

print("\nRAW INSPECTION COMPLETE")
