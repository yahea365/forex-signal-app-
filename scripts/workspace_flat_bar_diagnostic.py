#!/usr/bin/env python3
"""Investigate paired bid/ask flat M15 bars by UTC time; diagnostics only, no data repair."""
import csv, json, statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "history"
OUT = ROOT / "research-artifacts" / "flat_bar_diagnostic.json"
SOURCES = {
    "EURUSD": ("eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv", "eurusd-m15-ask-2y.csv"),
    "GBPUSD": ("gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv", "gbpusd-m15-ask-2y.csv"),
}

def load(path):
    rows = {}
    malformed = 0
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            try:
                ts = int(row.get("timestamp") or row.get("ts"))
                o, h, l, c = (float(row[k]) for k in ("open", "high", "low", "close"))
                if ts <= 0:
                    raise ValueError("invalid timestamp")
                rows[ts] = {"o": o, "h": h, "l": l, "c": c, "flat": o == h == l == c}
            except (TypeError, ValueError, KeyError):
                malformed += 1
    return rows, malformed

def utc_hour(ts):
    return datetime.fromtimestamp(ts / 1000, tz=timezone.utc).hour

def utc_weekday(ts):
    return datetime.fromtimestamp(ts / 1000, tz=timezone.utc).strftime("%A")

def run():
    report = {"research_only": True, "execution_enabled": False, "purpose": "Classify flat bars; do not infer vendor error or alter source rows.", "symbols": {}}
    for symbol, (bid_name, ask_name) in SOURCES.items():
        bid_path, ask_path = HISTORY / bid_name, HISTORY / ask_name
        if not bid_path.exists() or not ask_path.exists():
            report["symbols"][symbol] = {"status": "MISSING_SOURCE", "files": [bid_name, ask_name]}
            continue
        bid, bid_bad = load(bid_path)
        ask, ask_bad = load(ask_path)
        common = sorted(set(bid) & set(ask))
        bid_flat = [ts for ts in common if bid[ts]["flat"]]
        ask_flat = [ts for ts in common if ask[ts]["flat"]]
        both_flat = [ts for ts in common if bid[ts]["flat"] and ask[ts]["flat"]]
        bid_only = [ts for ts in common if bid[ts]["flat"] and not ask[ts]["flat"]]
        ask_only = [ts for ts in common if ask[ts]["flat"] and not bid[ts]["flat"]]
        flat_hour = Counter(utc_hour(ts) for ts in both_flat)
        weekday_totals = Counter(utc_weekday(ts) for ts in common)
        weekday_both_flat = Counter(utc_weekday(ts) for ts in both_flat)
        weekday_order = ("Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday")
        weekday_rates = {day: {"matched_bars":weekday_totals[day],"both_flat_bars":weekday_both_flat[day],
          "both_flat_ratio":weekday_both_flat[day]/weekday_totals[day] if weekday_totals[day] else None}
          for day in weekday_order}
        weekend_flat = weekday_both_flat["Saturday"]+weekday_both_flat["Sunday"]
        sunday_flat_hours = dict(sorted(Counter(utc_hour(ts) for ts in both_flat if utc_weekday(ts)=="Sunday").items()))
        weekday_total=sum(weekday_totals[d] for d in ("Monday","Tuesday","Wednesday","Thursday","Friday"))
        weekday_flat=sum(weekday_both_flat[d] for d in ("Monday","Tuesday","Wednesday","Thursday","Friday"))
        sunday_ratio=weekday_both_flat["Sunday"]/weekday_totals["Sunday"] if weekday_totals["Sunday"] else None
        weekday_flat_ratio=weekday_flat/weekday_total if weekday_total else None
        weekend_share=weekend_flat/len(both_flat) if both_flat else None
        closure_pattern=bool(sunday_ratio is not None and sunday_ratio>=.80 and weekend_share is not None and weekend_share>=.90 and weekday_flat_ratio is not None and weekday_flat_ratio<=.02)
        flat_classification=("LIKELY_SUNDAY_MARKET_CLOSURE_PLUS_MINOR_WEEKDAY_MAINTENANCE; confirm provider/session calendar" if closure_pattern else "UNRESOLVED; weekday/weekend and UTC-hour counts are descriptive, not proof of market closure or bad data")
        side_hour = {
            "bid_flat": dict(sorted(Counter(utc_hour(ts) for ts in bid_flat).items())),
            "ask_flat": dict(sorted(Counter(utc_hour(ts) for ts in ask_flat).items())),
            "both_flat": dict(sorted(flat_hour.items())),
        }
        spread_at_both_flat = [(ask[ts]["c"] - bid[ts]["c"]) for ts in both_flat]
        streaks, streak, previous_ts = [], 0, None
        for ts in common:
            if previous_ts is not None and ts-previous_ts != 900000:
                if streak: streaks.append(streak)
                streak=0
            if bid[ts]["flat"] and ask[ts]["flat"]:
                streak += 1
            else:
                if streak: streaks.append(streak)
                streak = 0
            previous_ts=ts
        if streak:
            streaks.append(streak)
        report["symbols"][symbol] = {
            "status": "DIAGNOSTIC_ONLY",
            "rows_bid": len(bid), "rows_ask": len(ask), "matched_timestamps": len(common),
            "malformed_bid_rows": bid_bad, "malformed_ask_rows": ask_bad,
            "flat_bid_count": len(bid_flat), "flat_ask_count": len(ask_flat),
            "both_sides_flat_count": len(both_flat), "bid_only_flat_count": len(bid_only), "ask_only_flat_count": len(ask_only),
            "both_flat_ratio_of_matched": len(both_flat) / len(common) if common else None,
            "both_flat_utc_hour_counts": dict(sorted(flat_hour.items())),
            "both_flat_utc_weekday_counts": {day:weekday_both_flat[day] for day in weekday_order},
            "utc_weekday_flat_rates": weekday_rates,
            "weekend_both_flat_count": weekend_flat,
            "weekend_share_of_both_flat": weekend_share,
            "sunday_both_flat_ratio": sunday_ratio,
            "sunday_flat_utc_hour_counts": sunday_flat_hours,
            "weekday_only_both_flat_count": weekday_flat,
            "weekday_only_both_flat_ratio": weekday_flat_ratio,
            "side_flat_utc_hour_counts": side_hour,
            "max_consecutive_both_flat_m15": max(streaks, default=0),
            "both_flat_streaks_over_4": sum(n > 4 for n in streaks),
            "spread_close_at_both_flat_median_raw_price": statistics.median(spread_at_both_flat) if spread_at_both_flat else None,
            "flat_source_classification": flat_classification,
        }
    report["overall_status"] = "REVIEW_REQUIRED"
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"overall_status": report["overall_status"], "symbols": list(report["symbols"])}, indent=2))

if __name__ == "__main__":
    run()
