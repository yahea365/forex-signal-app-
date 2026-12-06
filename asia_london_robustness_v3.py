import csv
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from collections import defaultdict

BASE = "history"
FILENAME = "gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv"

PIP = 0.0001
UTC = timezone.utc
TOKYO = ZoneInfo("Asia/Tokyo")
LONDON = ZoneInfo("Europe/London")

SPLIT_TS = int(datetime(
    2025, 12, 1, tzinfo=UTC
).timestamp() * 1000)

MOVE_BANDS = [(3, 8), (5, 10), (8, 12)]
TP_MULTIPLIERS = [1.0, 1.5, 2.0]
SPREADS = [1.8, 2.0, 2.5]

SL_MULTIPLIER = 1.0
HORIZON = 48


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

        if len(group) != expected:
            continue

        times = [x["t"] for x in group]

        if times != [
            key + i * 900000 for i in range(expected)
        ]:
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


def trend_and_atr(bars, signal_ts, duration):
    lo, hi = 0, len(bars)

    while lo < hi:
        mid = (lo + hi) // 2

        if bars[mid]["t"] + duration <= signal_ts:
            lo = mid + 1
        else:
            hi = mid

    closed = bars[:lo]

    if len(closed) < 55:
        return "UNKNOWN", None

    closes = [b["c"] for b in closed]

    e20 = ema(closes, 20)
    e50 = ema(closes, 50)
    last = closes[-1]

    if last > e20 > e50:
        trend = "BULL"
    elif last < e20 < e50:
        trend = "BEAR"
    else:
        trend = "NEUTRAL"

    trs = []

    for i in range(1, len(closed)):
        b = closed[i]
        previous = closed[i - 1]["c"]

        tr = max(
            b["h"] - b["l"],
            abs(b["h"] - previous),
            abs(b["l"] - previous)
        )
        trs.append(tr)

    atr = sum(trs[-14:]) / 14

    return trend, atr


def session_starts(rows, session):
    first = datetime.fromtimestamp(
        rows[0]["t"] / 1000, UTC
    ).date()

    last = datetime.fromtimestamp(
        rows[-1]["t"] / 1000, UTC
    ).date()

    starts = []
    day = first - timedelta(days=2)
    end = last + timedelta(days=2)

    while day <= end:

        if session == "TOKYO":
            local = datetime(
                day.year, day.month, day.day,
                9, 0, tzinfo=TOKYO
            )
        else:
            local = datetime(
                day.year, day.month, day.day,
                8, 0, tzinfo=LONDON
            )

        starts.append(int(
            local.astimezone(UTC).timestamp() * 1000
        ))

        day += timedelta(days=1)

    return starts


def evaluate_trade(
    bytime, entry_ts, direction, entry_bid,
    atr, spread_pips, tp_mult
):
    spread = spread_pips * PIP

    # BUY enters at ASK; SELL enters at BID.
    entry = (
        entry_bid + spread
        if direction == 1
        else entry_bid
    )

    stop_distance = SL_MULTIPLIER * atr
    target_distance = tp_mult * atr

    if direction == 1:
        tp_price = entry + target_distance
        sl_price = entry - stop_distance
    else:
        tp_price = entry - target_distance
        sl_price = entry + stop_distance

    future = [
        bytime.get(entry_ts + i * 900000)
        for i in range(HORIZON)
    ]

    if any(b is None for b in future):
        return None

    mfe = 0.0
    mae = 0.0
    outcome = "TIME"

    for b in future:

        if direction == 1:
            favorable = (b["h"] - entry) / PIP
            adverse = (entry - b["l"]) / PIP

            hit_sl = b["l"] <= sl_price
            hit_tp = b["h"] >= tp_price

        else:
            favorable = (
                entry - (b["l"] + spread)
            ) / PIP

            adverse = (
                (b["h"] + spread) - entry
            ) / PIP

            hit_sl = b["h"] + spread >= sl_price
            hit_tp = b["l"] + spread <= tp_price

        mfe = max(mfe, favorable)
        mae = max(mae, adverse)

        # If both levels are touched in one candle,
        # assume the stop was hit first.
        if hit_sl and hit_tp:
            outcome = "STOP_AMBIGUOUS"
            break

        if hit_sl:
            outcome = "STOP"
            break

        if hit_tp:
            outcome = "TARGET"
            break

    if outcome == "TARGET":
        net = target_distance / PIP

    elif outcome.startswith("STOP"):
        net = -stop_distance / PIP

    else:
        last = future[-1]["c"]

        if direction == 1:
            net = (last - entry) / PIP
        else:
            net = (entry - (last + spread)) / PIP

    return {
        "outcome": outcome,
        "net": net,
        "mfe": mfe,
        "mae": mae,
    }


def summarize(records):
    n = len(records)

    wins = sum(
        r["outcome"] == "TARGET"
        for r in records
    )

    losses = sum(
        r["outcome"].startswith("STOP")
        for r in records
    )

    times = sum(
        r["outcome"] == "TIME"
        for r in records
    )

    gross_profit = sum(
        max(0, r["net"]) for r in records
    )

    gross_loss = sum(
        -min(0, r["net"]) for r in records
    )

    pf = (
        gross_profit / gross_loss
        if gross_loss > 0 else float("inf")
    )

    return (
        n,
        wins * 100 / n,
        losses * 100 / n,
        times * 100 / n,
        sum(r["net"] for r in records) / n,
        pf,
        sum(r["mfe"] for r in records) / n,
        sum(r["mae"] for r in records) / n,
    )


def main():
    path = os.path.join(BASE, FILENAME)

    if not os.path.exists(path):
        print("FILE NOT FOUND:", path)
        return

    m15 = load(path)
    h1 = aggregate(m15, 60)
    h4 = aggregate(m15, 240)

    bytime = {b["t"]: b for b in m15}

    print("=" * 90)
    print("GBPUSD ROBUSTNESS TEST V3")
    print("M15:", len(m15), "| H1:", len(h1), "| H4:", len(h4))
    print("Period A: before 2025-12-01")
    print("Period B: from 2025-12-01")
    print("SL: 1 ATR | Horizon: 12 hours")
    print("Spread scenarios:", SPREADS)
    print("Commission and slippage are not included.")
    print("=" * 90)

    candidates = [
        ("TOKYO BUY BULL BULL", "TOKYO", 1, "BULL", "BULL"),
        ("LONDON SELL BEAR BEAR", "LONDON", -1, "BEAR", "BEAR"),
    ]

    for label, session, required_dir, required_h1, required_h4 in candidates:

        print("\n" + "#" * 90)
        print("SETUP:", label)

        groups = defaultdict(list)
        matching = 0
        skipped = 0

        for start in session_starts(m15, session):

            first_eight = [
                bytime.get(start + i * 900000)
                for i in range(8)
            ]

            entry_ts = start + 8 * 900000
            entry_bar = bytime.get(entry_ts)

            if any(b is None for b in first_eight) or entry_bar is None:
                skipped += 1
                continue

            move = (
                first_eight[-1]["c"] -
                first_eight[0]["o"]
            ) / PIP

            direction = 1 if move > 0 else -1

            if direction != required_dir:
                continue

            t1, atr = trend_and_atr(
                h1, entry_ts, 3600000
            )

            t4, _ = trend_and_atr(
                h4, entry_ts, 14400000
            )

            if t1 != required_h1 or t4 != required_h4:
                continue

            if atr is None:
                continue

            bands = [
                (low, high)
                for low, high in MOVE_BANDS
                if low <= abs(move) < high
            ]

            if not bands:
                continue

            matching += 1
            period = (
                "A" if entry_ts < SPLIT_TS else "B"
            )

            for low, high in bands:

                band_name = f"{low}-{high}"

                for spread in SPREADS:

                    for tp_mult in TP_MULTIPLIERS:

                        result = evaluate_trade(
                            bytime,
                            entry_ts,
                            direction,
                            entry_bar["o"],
                            atr,
                            spread,
                            tp_mult
                        )

                        if result is None:
                            continue

                        key = (
                            band_name,
                            spread,
                            tp_mult,
                            period
                        )

                        groups[key].append(result)

        print(
            "Matching signals:", matching,
            "| Missing session bars:", skipped
        )

        print(
            "MOVE | SPR | TP-ATR | PERIOD | N | "
            "TP% | SL% | TIME% | AVG NET | PF | MFE | MAE"
        )

        for key in sorted(
            groups,
            key=lambda k: (
                float(k[0].split("-")[0]),
                k[1], k[2], k[3]
            )
        ):

            values = summarize(groups[key])

            n, tp, sl, tm, avg, pf, mfe, mae = values

            pf_text = (
                "INF" if pf == float("inf")
                else f"{pf:.2f}"
            )

            print(
                f"{key[0]:>5} | "
                f"{key[1]:>3.1f} | "
                f"{key[2]:>4.1f} | "
                f"{key[3]:>2} | "
                f"{n:>3} | "
                f"{tp:>5.1f} | "
                f"{sl:>5.1f} | "
                f"{tm:>5.1f} | "
                f"{avg:>7.2f} | "
                f"{pf_text:>5} | "
                f"{mfe:>6.2f} | "
                f"{mae:>6.2f}"
            )

        print(
            "Note: samples with fewer than 30 trades "
            "are especially uncertain."
        )

    print("\nROBUSTNESS TEST COMPLETED")


if __name__ == "__main__":
    main()
