"""Transparent economic-release impact research for ELIA QUANT.

Stage 1: event-study returns around releases.
Stage 2: standardized actual-vs-consensus surprise regression.
No causal claims, no signal gating, and no trade execution.
"""
from __future__ import annotations

from collections import defaultdict
from math import sqrt, log
from statistics import mean, stdev
from typing import Any, Iterable

WINDOWS_MINUTES = (15, 60, 120)
SUPPORTED_PAIRS = {"EURUSD": ("EUR", "USD"), "GBPUSD": ("GBP", "USD")}


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def _bar_series(rows: Any) -> list[tuple[int, float]]:
    if not isinstance(rows, list):
        return []
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            ts = int(row.get("ts") or row.get("timestamp") or 0)
            close = _number(row.get("close"))
        except (TypeError, ValueError):
            continue
        if ts > 0 and close is not None and close > 0:
            out.append((ts, close))
    return sorted(set(out))


def _price_at_or_before(series: list[tuple[int, float]], target_ms: int) -> float | None:
    # Binary search avoids scanning a large candle history for every event.
    lo, hi = 0, len(series)
    while lo < hi:
        mid = (lo + hi) // 2
        if series[mid][0] <= target_ms:
            lo = mid + 1
        else:
            hi = mid
    return series[lo - 1][1] if lo else None


def _log_return(start: float | None, end: float | None) -> float | None:
    if start is None or end is None or start <= 0 or end <= 0:
        return None
    return log(end / start) * 10_000.0  # log return in basis points


def _mean_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "mean_bps": None, "std_bps": None, "t_stat_descriptive": None}
    avg = mean(values)
    sd = stdev(values) if len(values) > 1 else None
    # A descriptive t-stat only; no p-value is asserted, especially at small n.
    t_stat = avg / (sd / sqrt(len(values))) if sd and sd > 0 else None
    return {"n": len(values), "mean_bps": round(avg, 4),
            "std_bps": round(sd, 4) if sd is not None else None,
            "t_stat_descriptive": round(t_stat, 3) if t_stat is not None else None}


def _surprise_history(events: list[dict[str, Any]]) -> dict[str, list[float]]:
    history: dict[str, list[float]] = defaultdict(list)
    for event in events:
        actual, consensus = _number(event.get("actual")), _number(event.get("forecast", event.get("consensus")))
        code = str(event.get("series_code") or event.get("name") or "").strip().lower()
        if code and actual is not None and consensus is not None:
            history[code].append(actual - consensus)
    return history


def evaluate_economic_event_impact(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Summarize resolved release impacts from available closed candles.

    Requires timestamped actual/consensus values and candles after release.
    Unresolved upcoming events are reported as pending and never imputed.
    """
    news = snapshot.get("news") if isinstance(snapshot.get("news"), dict) else {}
    raw_events = news.get("events") if isinstance(news.get("events"), list) else []
    now_ms = int(_number(snapshot.get("now_ms")) or 0)
    events = [e for e in raw_events if isinstance(e, dict)]
    surprise_history = _surprise_history(events)

    result: dict[str, Any] = {
        "state": "RESEARCH_ONLY",
        "model_version": "event-study-surprise-v1",
        "method": ["closed-candle event study", "standardized surprise regression"],
        "windows_minutes": list(WINDOWS_MINUTES),
        "pairs": {},
        "pending_events": 0,
        "resolved_events": 0,
        "limitations": [
            "تقویم فعلی ممکن است Actual/Forecast/بازنگری تاریخی کافی نداشته باشد.",
            "بدون تاریخچه رویدادهای ذخیره‌شده، نمونه کوچک است و نتیجه تعمیم‌پذیر نیست.",
            "بازده مشاهده‌شده همبستگی رویدادی است، نه اثبات علیت.",
            "GARCH/VAR/NLP/ML تا تأمین تاریخچه کافی و اعتبارسنجی خارج از نمونه فعال نمی‌شوند.",
        ],
        "can_block_or_modify_signals": False,
        "execution_enabled": False,
    }

    normalized = []
    for event in events:
        ts = _number(event.get("event_at_ms"))
        actual = _number(event.get("actual"))
        consensus = _number(event.get("forecast", event.get("consensus")))
        if ts is None or ts > now_ms or actual is None or consensus is None:
            result["pending_events"] += 1
            continue
        normalized.append((event, int(ts), actual, consensus))
    result["resolved_events"] = len(normalized)

    for symbol, (base_ccy, quote_ccy) in SUPPORTED_PAIRS.items():
        frames = snapshot.get("bars", {}).get(symbol, {})
        # M5 is preferred for intraday response windows; no synthetic candles.
        series = _bar_series(frames.get("M5") or frames.get("M15") or [])
        by_key: dict[str, dict[str, Any]] = {}
        for event, event_ts, actual, consensus in normalized:
            currency = str(event.get("currency") or "").upper()
            if currency not in {base_ccy, quote_ccy}:
                continue
            key = str(event.get("series_code") or event.get("name") or "unknown").strip().lower()
            history = surprise_history.get(key, [])
            raw_surprise = actual - consensus
            scale = stdev(history) if len(history) >= 5 else None
            standardized = raw_surprise / scale if scale and scale > 0 else None
            # Return in the event currency's direction, not merely pair direction.
            currency_sign = 1.0 if currency == base_ccy else -1.0
            before = _price_at_or_before(series, event_ts - 15 * 60_000)
            row = by_key.setdefault(key, {
                "indicator": event.get("name") or key,
                "currency": currency,
                "observations": [],
                "surprise_scale_n": len(history),
            })
            item = {"event_at_ms": event_ts, "raw_surprise": raw_surprise,
                    "standardized_surprise": standardized, "returns": {}}
            for minutes in WINDOWS_MINUTES:
                after = _price_at_or_before(series, event_ts + minutes * 60_000)
                value = _log_return(before, after)
                item["returns"][str(minutes)] = round(value * currency_sign, 4) if value is not None else None
            row["observations"].append(item)

        summaries = []
        for key, group in by_key.items():
            observations = group["observations"]
            windows = {}
            for minutes in WINDOWS_MINUTES:
                vals = [o["returns"][str(minutes)] for o in observations
                        if o["returns"].get(str(minutes)) is not None]
                windows[str(minutes)] = _mean_stats(vals)
            regression = {}
            for minutes in WINDOWS_MINUTES:
                samples = [(o["standardized_surprise"], o["returns"][str(minutes)])
                           for o in observations
                           if o["standardized_surprise"] is not None
                           and o["returns"].get(str(minutes)) is not None]
                if len(samples) >= 5:
                    xs, ys = [x for x, _ in samples], [y for _, y in samples]
                    xbar, ybar = mean(xs), mean(ys)
                    variance = sum((x - xbar) ** 2 for x in xs)
                    beta = sum((x - xbar) * (y - ybar) for x, y in samples) / variance if variance > 0 else None
                    regression[str(minutes)] = {
                        "n": len(samples),
                        "beta_bps_per_surprise_sd": round(beta, 4) if beta is not None else None,
                        "state": "DESCRIPTIVE_ONLY",
                    }
                else:
                    regression[str(minutes)] = {"n": len(samples), "state": "INSUFFICIENT_SAMPLE"}
            summaries.append({
                "indicator": group["indicator"], "currency": group["currency"],
                "event_study": windows, "surprise_regression": regression,
                "raw_observations": observations,
            })
        result["pairs"][symbol] = {
            "state": "AVAILABLE" if summaries else "INSUFFICIENT_HISTORY",
            "price_source": "closed M5/M15 candles",
            "indicators": summaries,
        }
    return result
