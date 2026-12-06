import csv
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from collections import defaultdict

BASE = "history"

FILES = {
    "EURUSD": "eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
    "GBPUSD": "gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv",
}

PIP = {"EURUSD": 0.0001, "GBPUSD": 0.0001}

# فرض اولیه اسپرد؛ بعداً با اسپرد واقعی حساب جایگزین می‌کنیم.
SPREAD = {"EURUSD": 1.5, "GBPUSD": 1.8}

UTC = timezone.utc
SPLIT_TS = int(datetime(2025, 12, 1, tzinfo=UTC).timestamp() * 1000)
TOKYO = ZoneInfo("Asia/Tokyo")
LONDON = ZoneInfo("Europe/London")


def load(path):
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            rows.append({
                "t": int(r["timestamp"]),
                "o": float(r["open"]),
                "h": float(r["high"]),
                "l": float(r["low"]),
                "c": float(r["close"]),
            })
    rows.sort(key=lambda x: x["t"])
    return rows


def aggregate(rows, minutes):
    step = minutes * 60000
    buckets = defaultdict(list)

    for r in rows:
        key = (r["t"] // step) * step
        buckets[key].append(r)

    result = []
    expected = minutes // 15

    for key in sorted(buckets):
        group = sorted(buckets[key], key=lambda x: x["t"])

        # کنترل تعداد و پیوستگی کندل‌های M15
        times = [x["t"] for x in group]
        correct = (
            len(group) == expected
            and times == [key + i * 900000 for i in range(expected)]
        )

        if not correct:
            continue

        result.append({
            "t": key,
            "o": group[0]["o"],
            "h": max(x["h"] for x in group),
            "l": min(x["l"] for x in group),
            "c": group[-1]["c"],
        })

    return result


def ema(values, period):
    if len(values) < period:
        return None

    value = sum(values[:period]) / period
    alpha = 2 / (period + 1)

    for x in values[period:]:
        value = alpha * x + (1 - alpha) * value

    return value


def trend_at(bars, signal_ts, duration):
    closed = [b for b in bars if b["t"] + duration <= signal_ts]

    if len(closed) < 55:
        return "UNKNOWN"

    closes = [b["c"] for b in closed]
    e20 = ema(closes, 20)
    e50 = ema(closes, 50)
    last = closes[-1]

    if e20 is None or e50 is None:
        return "UNKNOWN"

    if last > e20 > e50:
        return "BULL"

    if last < e20 < e50:
        return "BEAR"

    return "NEUTRAL"


def atr_at(bars, signal_ts, duration, period=14):
    closed = [b for b in bars if b["t"] + duration <= signal_ts]

    if len(closed) < period + 1:
        return None

    trs = []

    for i in range(1, len(closed)):
        b = closed[i]
        prev = closed[i - 1]["c"]

        tr = max(
            b["h"] - b["l"],
            abs(b["h"] - prev),
            abs(b["l"] - prev)
        )
        trs.append(tr)

    if len(trs) < period:
        return None

    return sum(trs[-period:]) / period


def session_starts(rows, session):
    first = datetime.fromtimestamp(rows[0]["t"] / 1000, UTC).date()
    last = datetime.fromtimestamp(rows[-1]["t"] / 1000, UTC).date()

    starts = []
    day = first - timedelta(days=2)
    end = last + timedelta(days=2)

    while day <= end:
        if session == "TOKYO":
            local = datetime(day.year, day.month, day.day, 9, 0, tzinfo=TOKYO)
            starts.append(int(local.astimezone(UTC).timestamp() * 1000))

        elif session == "LONDON":
            local = datetime(day.year, day.month, day.day, 8, 0, tzinfo=LONDON)
            starts.append(int(local.astimezone(UTC).timestamp() * 1000))

        day += timedelta(days=1)

    return starts


def evaluate_trade(m15, bytime, entry_ts, direction, entry_bid,
                   atr, pip, spread_pips):

    spread = spread_pips * pip

    # ورود BUY با ASK و ورود SELL با BID
    entry = entry_bid + spread if direction == 1 else entry_bid

    risk = atr
    target = 1.5 * risk
    stop = risk

    if direction == 1:
        tp_price = entry + target
        sl_price = entry - stop
    else:
        tp_price = entry - target
        sl_price = entry + stop

    future = [
        b for b in m15
        if entry_ts <= b["t"] < entry_ts + 12 * 3600000
    ]

    if len(future) != 48:
        return None

    if any(
        future[i]["t"] != entry_ts + i * 900000
        for i in range(48)
    ):
        return None

    mfe = 0.0
    mae = 0.0
    outcome = "TIME"

    for b in future:
        if direction == 1:
            favorable = (b["h"] - entry) / pip
            adverse = (entry - b["l"]) / pip
            hit_sl = b["l"] <= sl_price
            hit_tp = b["h"] >= tp_price
        else:
            favorable = (entry - (b["l"] + spread)) / pip
            adverse = ((b["h"] + spread) - entry) / pip
            hit_sl = b["h"] + spread >= sl_price
            hit_tp = b["l"] + spread <= tp_price

        mfe = max(mfe, favorable)
        mae = max(mae, adverse)

        # اگر هر دو در یک کندل لمس شوند، محافظه‌کارانه STOP
        if hit_sl and hit_tp:
            outcome = "STOP_AMBIGUOUS"
            break
        elif hit_sl:
            outcome = "STOP"
            break
        elif hit_tp:
            outcome = "TARGET"
            break

    if outcome == "TARGET":
        net = target / pip
    elif outcome.startswith("STOP"):
        net = -(stop / pip)
    else:
        last = future[-1]["c"]
        if direction == 1:
            net = (last - entry) / pip
        else:
            net = (entry - (last + spread)) / pip

    return {
        "mfe": mfe,
        "mae": mae,
        "net": net,
        "outcome": outcome,
    }


def main():
    for symbol, filename in FILES.items():
        path = os.path.join(BASE, filename)

        print("\n" + "=" * 70)
        print(symbol)

        if not os.path.exists(path):
            print("FILE NOT FOUND:", path)
            continue

        m15 = load(path)
        h1 = aggregate(m15, 60)
        h4 = aggregate(m15, 240)

        bytime = {b["t"]: b for b in m15}

        print(
            "M15:", len(m15),
            "| H1:", len(h1),
            "| H4:", len(h4)
        )

        for session in ("TOKYO", "LONDON"):
            groups = defaultdict(list)
            skipped = 0

            for start in session_starts(m15, session):
                asia = [bytime.get(start + i * 900000) for i in range(8)]
                entry_ts = start + 2 * 3600000
                entry_bar = bytime.get(entry_ts)

                if any(x is None for x in asia) or entry_bar is None:
                    skipped += 1
                    continue

                net_move = (asia[-1]["c"] - asia[0]["o"]) / PIP[symbol]

                if abs(net_move) < 5 or abs(net_move) > 10:
                    continue

                direction = 1 if net_move > 0 else -1
                side = "BUY" if direction == 1 else "SELL"

                t1 = trend_at(h1, entry_ts, 3600000)
                t4 = trend_at(h4, entry_ts, 14400000)
                atr = atr_at(h1, entry_ts, 3600000)

                if t1 in ("UNKNOWN",) or t4 in ("UNKNOWN",) or atr is None:
                    continue

                result = evaluate_trade(
                    m15, bytime, entry_ts, direction,
                    entry_bar["o"], atr, PIP[symbol],
                    SPREAD[symbol]
                )

                if result is None:
                    continue

                period = "A" if entry_ts < SPLIT_TS else "B"

                key = (period, side, t1, t4)
                groups[key].append(result)
                groups[(period, "ALL")].append(result)

            print("\nSESSION:", session, "| skipped:", skipped)

            for key, records in sorted(
                groups.items(),
                key=lambda x: (x[0] != "ALL", str(x[0]))
            ):
                if len(records) < 10:
                    continue

                n = len(records)
                wins = sum(r["outcome"] == "TARGET" for r in records)
                losses = sum(r["outcome"].startswith("STOP") for r in records)
                times = sum(r["outcome"] == "TIME" for r in records)

                avg_net = sum(r["net"] for r in records) / n
                avg_mfe = sum(r["mfe"] for r in records) / n
                avg_mae = sum(r["mae"] for r in records) / n

                print(
                    key,
                    "| n:", n,
                    "| TP:", round(wins / n * 100, 1), "%",
                    "| SL:", round(losses / n * 100, 1), "%",
                    "| TIME:", round(times / n * 100, 1), "%",
                    "| avg net:", round(avg_net, 2), "pips",
                    "| MFE:", round(avg_mfe, 2),
                    "| MAE:", round(avg_mae, 2)
                )

    print("\nTEST COMPLETED")


if __name__ == "__main__":
    main()
