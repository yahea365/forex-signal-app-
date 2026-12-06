import csv, os, math

FILES = {
 "EURUSD": (
  "history/eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
  "history/eurusd-m15-ask-2y.csv"),
 "GBPUSD": (
  "history/gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv",
  "history/gbpusd-m15-ask-2y.csv")
}

def load(path):
    data = {}
    with open(path) as f:
        for n, r in enumerate(csv.DictReader(f), 2):
            t = int(r["timestamp"])
            v = [float(r[k]) for k in ("open","high","low","close")]
            o,h,l,c = v
            if not all(map(math.isfinite,v)):
                raise ValueError(f"Invalid number: {path}:{n}")
            if h < max(o,l,c) or l > min(o,h,c):
                raise ValueError(f"Invalid OHLC: {path}:{n}")
            if t in data:
                raise ValueError(f"Duplicate timestamp: {path}:{n}")
            data[t] = v
    return data

for symbol, paths in FILES.items():
    print("\n==========", symbol, "==========")
    bid, ask = map(load, paths)
    bt, at = set(bid), set(ask)
    common = sorted(bt & at)
    print("BID rows:", len(bid))
    print("ASK rows:", len(ask))
    print("Missing ASK:", len(bt-at))
    print("Extra ASK:", len(at-bt))

    if bt != at:
        print("RESULT: FAIL - timestamp mismatch")
        continue

    spreads = [(ask[t][0]-bid[t][0])*10000 for t in common]
    if min(spreads) < 0:
        print("RESULT: FAIL - negative spread")
        continue

    s = sorted(spreads)
    def pct(p):
        return round(s[int((len(s)-1)*p)], 3)

    gaps = sum(common[i]-common[i-1] != 900000
               for i in range(1,len(common)))

    print("First timestamp:", common[0])
    print("Last timestamp:", common[-1])
    print("Non-15m intervals:", gaps)
    print("Spread min:", round(min(s),3))
    print("Spread median:", pct(.50))
    print("Spread mean:", round(sum(s)/len(s),3))
    print("Spread P90:", pct(.90))
    print("Spread P95:", pct(.95))
    print("Spread P99:", pct(.99))
    print("Spread max:", round(max(s),3))

    for x in (1,2,3,5,10,15,20):
        count = sum(v > x for v in s)
        print(f"Spread > {x}: {count} ({count/len(s)*100:.2f}%)")

    print("RESULT: PASS")

print("\nVALIDATION FINISHED")
