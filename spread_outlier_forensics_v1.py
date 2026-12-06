from research_engine_v3 import load_pair
from datetime import datetime, timezone
from collections import defaultdict

FILES = {
    "EURUSD": (
        "eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
        "eurusd-m15-ask-2y.csv",
        2.0
    ),
    "GBPUSD": (
        "gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv",
        "gbpusd-m15-ask-2y.csv",
        3.0
    )
}

for symbol, (bid, ask, limit) in FILES.items():

    rows = load_pair(symbol, bid, ask)

    records = []

    for r in rows:

        dt = datetime.fromtimestamp(
            r["ts"] / 1000,
            timezone.utc
        )

        if dt.weekday() >= 5:
            continue

        spreads = {
            "OPEN": (r["ask_open"] - r["bid_open"]) * 10000,
            "HIGH": (r["ask_high"] - r["bid_high"]) * 10000,
            "LOW": (r["ask_low"] - r["bid_low"]) * 10000,
            "CLOSE": (r["ask_close"] - r["bid_close"]) * 10000,
        }

        records.append({
            "dt": dt,
            "spreads": spreads
        })

    print("\n" + "=" * 75)
    print(symbol, "OUTLIER FORENSICS")
    print("=" * 75)

    for field in ("OPEN", "HIGH", "LOW", "CLOSE"):

        ranked = sorted(
            records,
            key=lambda x: x["spreads"][field],
            reverse=True
        )

        print(f"\nTOP 10 {field} SPREADS")

        for item in ranked[:10]:

            print(
                item["dt"].strftime("%Y-%m-%d %H:%M UTC"),
                f"{item['spreads'][field]:.2f} pips"
            )

    print("\n--- OUTLIER DATE DISTRIBUTION ---")

    date_counts = defaultdict(int)

    for item in records:

        spread = item["spreads"]["OPEN"]

        if spread > limit:

            date_counts[
                item["dt"].strftime("%Y-%m-%d")
            ] += 1

    for date, count in sorted(
        date_counts.items(),
        key=lambda x: x[1],
        reverse=True
    )[:20]:

        print(date, "count=", count)

    print("\n--- CONSECUTIVE OUTLIER CANDLES ---")

    streaks = []
    current = []

    for item in records:

        if item["spreads"]["OPEN"] > limit:

            if current:
                delta = (
                    item["dt"] - current[-1]["dt"]
                ).total_seconds()

                if delta == 900:
                    current.append(item)
                else:
                    if len(current) >= 2:
                        streaks.append(current)
                    current = [item]
            else:
                current = [item]

        else:
            if len(current) >= 2:
                streaks.append(current)
            current = []

    if len(current) >= 2:
        streaks.append(current)

    streaks.sort(key=len, reverse=True)

    for streak in streaks[:15]:

        print(
            streak[0]["dt"].strftime("%Y-%m-%d %H:%M"),
            "to",
            streak[-1]["dt"].strftime("%H:%M"),
            "UTC | candles:",
            len(streak),
            "| maximum:",
            round(max(
                x["spreads"]["OPEN"] for x in streak
            ), 2),
            "pips"
        )

print("\nFORENSICS COMPLETE")
