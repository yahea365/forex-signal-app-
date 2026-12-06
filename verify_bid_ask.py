import csv, glob

for symbol in ["eurusd", "gbpusd"]:
    bid_file = glob.glob(
        f"history/{symbol}-m15-bid-2024*.csv"
    )[0]

    ask_file = glob.glob(
        f"history/{symbol}-m15-ask-2y.csv"
    )[0]

    with open(bid_file, newline="") as f:
        bid = list(csv.DictReader(f))

    with open(ask_file, newline="") as f:
        ask = list(csv.DictReader(f))

    print("\n========", symbol.upper(), "========")
    print("BID rows:", len(bid))
    print("ASK rows:", len(ask))

    mismatches = 0
    negative = 0
    invalid = 0
    spreads = []

    for b, a in zip(bid, ask):
        if b["timestamp"] != a["timestamp"]:
            mismatches += 1
            continue

        for field in ["open", "high", "low", "close"]:
            spread = (
                float(a[field]) - float(b[field])
            ) * 10000

            spreads.append(spread)

            if spread < 0:
                negative += 1

        if len(spreads) >= 4:
            pass

    if len(bid) != len(ask):
        invalid += abs(len(bid) - len(ask))

    print("Timestamp mismatches:", mismatches)
    print("Negative spread values:", negative)
    print("Row count difference:", invalid)

    if spreads:
        spreads.sort()
        print("Median spread:", round(
            spreads[len(spreads)//2], 2
        ), "pips")
        print("90th percentile:", round(
            spreads[int(len(spreads)*0.9)], 2
        ), "pips")
        print("Maximum:", round(max(spreads), 2), "pips")
