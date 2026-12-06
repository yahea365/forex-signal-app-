from research_engine_v3 import load_pair
from datetime import datetime, timezone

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

FIELDS = [
    "open", "high", "low", "close"
]

for symbol, (bid_file, ask_file) in FILES.items():

    rows = load_pair(symbol, bid_file, ask_file)

    print("\n" + "=" * 75)
    print(symbol, "STALE QUOTE AUDIT")
    print("=" * 75)

    previous = None
    stats = {
        "bid_stale": 0,
        "ask_stale": 0,
        "both_stale": 0,
        "bid_only_stale": 0,
        "ask_only_stale": 0,
    }

    streaks = {
        "BID": [],
        "ASK": [],
        "BOTH": [],
    }

    current = {
        "BID": [],
        "ASK": [],
        "BOTH": [],
    }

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

        prev_dt, prev_bid, prev_ask = previous

        continuous = (
            (dt - prev_dt).total_seconds() == 900
        )

        bid_same = bid == prev_bid
        ask_same = ask == prev_ask

        if continuous:

            if bid_same:
                stats["bid_stale"] += 1

            if ask_same:
                stats["ask_stale"] += 1

            if bid_same and ask_same:
                stats["both_stale"] += 1

            elif bid_same:
                stats["bid_only_stale"] += 1

            elif ask_same:
                stats["ask_only_stale"] += 1

        for side, condition in [
            ("BID", bid_same),
            ("ASK", ask_same),
            ("BOTH", bid_same and ask_same),
        ]:

            if continuous and condition:

                if not current[side]:
                    current[side] = [prev_dt, dt]
                else:
                    current[side].append(dt)

            else:

                if len(current[side]) >= 3:
                    streaks[side].append(current[side])

                current[side] = []

        previous = (dt, bid, ask)

    for side in streaks:

        if len(current[side]) >= 3:
            streaks[side].append(current[side])

    print("\nCOUNTS:")
    for key, value in stats.items():
        print(key, value)

    for side in ("BID", "ASK", "BOTH"):

        ranked = sorted(
            streaks[side],
            key=len,
            reverse=True
        )

        print("\nLONGEST", side, "STALE PERIODS")

        for seq in ranked[:10]:

            start = seq[0]
            end = seq[-1]

            duration = (len(seq) * 15) / 60

            print(
                start.strftime("%Y-%m-%d %H:%M"),
                "to",
                end.strftime("%Y-%m-%d %H:%M"),
                "UTC | candles:",
                len(seq),
                "| hours:",
                round(duration, 2)
            )

print("\nSTALE QUOTE AUDIT COMPLETE")
