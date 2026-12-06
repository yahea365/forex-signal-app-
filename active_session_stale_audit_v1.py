from research_engine_v3 import load_pair
from datetime import datetime, timezone
from collections import defaultdict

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

FIELDS = ["open", "high", "low", "close"]

for symbol, (bid_file, ask_file) in FILES.items():

    rows = load_pair(symbol, bid_file, ask_file)

    print("\n" + "=" * 75)
    print(symbol, "WEEKDAY STALE AUDIT")
    print("=" * 75)

    counts = defaultdict(int)
    examples = []
    streaks = []
    current = []

    previous = None

    for r in rows:

        dt = datetime.fromtimestamp(
            r["ts"] / 1000,
            timezone.utc
        )

        bid = tuple(r[f"bid_{x}"] for x in FIELDS)
        ask = tuple(r[f"ask_{x}"] for x in FIELDS)

        if previous is None:
            previous = (dt, bid, ask)
            continue

        pdt, pbid, pask = previous

        continuous = (
            (dt - pdt).total_seconds() == 900
        )

        same_bid = bid == pbid
        same_ask = ask == pask
        both = same_bid and same_ask

        weekday = dt.weekday() < 5

        if continuous and weekday:

            counts["weekday_transitions"] += 1

            if both:
                counts["both_stale"] += 1

                if len(examples) < 30:
                    examples.append(dt)

                if not current:
                    current = [pdt, dt]
                else:
                    current.append(dt)

            else:
                if len(current) >= 3:
                    streaks.append(current)
                current = []

            if same_bid:
                counts["bid_stale"] += 1

            if same_ask:
                counts["ask_stale"] += 1

            # Hourly distribution
            if both:
                counts[f"hour_{dt.hour:02d}"] += 1

        else:
            if len(current) >= 3:
                streaks.append(current)
            current = []

        previous = (dt, bid, ask)

    if len(current) >= 3:
        streaks.append(current)

    print("\nCOUNTS")
    for key in (
        "weekday_transitions",
        "bid_stale",
        "ask_stale",
        "both_stale",
    ):
        print(key, counts[key])

    print("\nBOTH STALE BY UTC HOUR")
    for hour in range(24):
        key = f"hour_{hour:02d}"
        print(f"{hour:02d}:00 | {counts[key]}")

    print("\nLONGEST WEEKDAY STALE STREAKS")

    for seq in sorted(streaks, key=len, reverse=True)[:15]:
        print(
            seq[0].strftime("%Y-%m-%d %H:%M"),
            "to",
            seq[-1].strftime("%Y-%m-%d %H:%M"),
            "UTC | transitions:",
            len(seq) - 1,
            "| hours:",
            round((len(seq) - 1) * 0.25, 2)
        )

    print("\nFIRST 30 WEEKDAY STALE EXAMPLES")
    for dt in examples:
        print(dt.strftime("%Y-%m-%d %H:%M UTC"))

print("\nACTIVE SESSION AUDIT COMPLETE")
