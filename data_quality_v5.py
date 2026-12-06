import csv, glob

for symbol in ["eurusd", "gbpusd"]:
    files = glob.glob(
        f"history/{symbol}-m15-bid-2024*.csv"
    )
    if not files:
        print("Missing:", symbol)
        continue

    with open(files[0], newline="") as f:
        rows = list(csv.DictReader(f))

    timestamps = []
    ranges = []
    invalid = 0
    flat = 0

    for r in rows:
        t = int(r["timestamp"])
        o = float(r["open"])
        h = float(r["high"])
        l = float(r["low"])
        c = float(r["close"])

        timestamps.append(t)

        if h < max(o,c) or l > min(o,c) or h < l:
            invalid += 1

        if h == l:
            flat += 1

        ranges.append((h-l)*10000)

    gaps = [
        (b-a)/60000
        for a,b in zip(timestamps,timestamps[1:])
        if b-a > 900000
    ]

    ranges.sort()

    print("\n========",symbol.upper(),"========")
    print("Candles:",len(rows))
    print("Invalid candles:",invalid)
    print("Flat candles:",flat)
    print("Time gaps:",len(gaps))
    print("Largest gap minutes:",round(max(gaps),1) if gaps else 0)
    print("Median range:",round(ranges[len(ranges)//2],2))
    print("P90 range:",round(ranges[int(len(ranges)*.9)],2))
