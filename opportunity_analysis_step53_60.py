"""Steps 53-60: conservative multi-timeframe opportunity diagnostics.

This module creates research candidates only. It never authorizes orders and never
claims that its technical score is a probability of profit. Live readiness is an
explicit external prerequisite; absent/unverified readiness always returns WAIT.
"""
from __future__ import annotations
from typing import Any
import math

from signal_engine_v1 import validate_bars, indicators, trend, TF_MS, PIP, SPREAD_CAP_PIPS

MODE_FRAMES = {
    "SCALP": ("M5", "M15", "H1", "H4"),
    "SWING": ("H1", "H4", "D1"),
}


def _wait(reason: str, **extra: Any) -> dict[str, Any]:
    return {"status": "WAIT", "reason": reason, "candidate": None,
            "signal_eligible": False, "execution_enabled": False, **extra}


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    current = sum(values[:period]) / period
    out[period - 1] = current
    alpha = 2.0 / (period + 1)
    for i in range(period, len(values)):
        current = alpha * values[i] + (1 - alpha) * current
        out[i] = current
    return out


def trend_diagnostics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """EMA20/50 direction plus EMA20 slope; neutral/unknown are not bullish/bearish."""
    closes = [float(row["close"]) for row in rows]
    e20, e50 = _ema(closes, 20), _ema(closes, 50)
    if len(closes) < 55 or e20[-1] is None or e50[-1] is None or e20[-4] is None:
        return {"state": "UNKNOWN", "ema20": None, "ema50": None, "slope": None}
    slope = float(e20[-1]) - float(e20[-4])
    if closes[-1] > float(e20[-1]) > float(e50[-1]) and slope > 0:
        state = "BUY"
    elif closes[-1] < float(e20[-1]) < float(e50[-1]) and slope < 0:
        state = "SELL"
    else:
        state = "NEUTRAL"
    return {"state": state, "ema20": round(float(e20[-1]), 8),
            "ema50": round(float(e50[-1]), 8), "slope": round(slope, 8)}


def confirmed_pivots(rows: list[dict[str, Any]], left: int = 2, right: int = 2) -> dict[str, list[dict[str, Any]]]:
    """Return pivots only after `right` later bars have closed (no look-ahead)."""
    highs: list[dict[str, Any]] = []
    lows: list[dict[str, Any]] = []
    if left < 1 or right < 1:
        raise ValueError("left/right must be positive")
    for i in range(left, len(rows) - right):
        high = float(rows[i]["high"])
        low = float(rows[i]["low"])
        if all(high > float(rows[j]["high"]) for j in range(i-left, i)) and all(
            high >= float(rows[j]["high"]) for j in range(i+1, i+right+1)
        ):
            highs.append({"index": i, "price": high, "confirmed_at_index": i + right})
        if all(low < float(rows[j]["low"]) for j in range(i-left, i)) and all(
            low <= float(rows[j]["low"]) for j in range(i+1, i+right+1)
        ):
            lows.append({"index": i, "price": low, "confirmed_at_index": i + right})
    return {"highs": highs, "lows": lows}


def structure_diagnostics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    pivots = confirmed_pivots(rows)
    highs, lows = pivots["highs"], pivots["lows"]
    state = "UNKNOWN"
    if len(highs) >= 2 and len(lows) >= 2:
        hh = highs[-1]["price"] > highs[-2]["price"]
        hl = lows[-1]["price"] > lows[-2]["price"]
        lh = highs[-1]["price"] < highs[-2]["price"]
        ll = lows[-1]["price"] < lows[-2]["price"]
        if hh and hl:
            state = "BULLISH"
        elif lh and ll:
            state = "BEARISH"
        else:
            state = "RANGE"
    close = float(rows[-1]["close"])
    last_high = highs[-1]["price"] if highs else None
    last_low = lows[-1]["price"] if lows else None
    bos = "NONE"
    if last_high is not None and close > last_high:
        bos = "BULLISH_BOS"
    elif last_low is not None and close < last_low:
        bos = "BEARISH_BOS"
    return {"state": state, "bos": bos,
            "last_confirmed_pivot_high": last_high,
            "last_confirmed_pivot_low": last_low,
            "pivot_high_count": len(highs), "pivot_low_count": len(lows)}


def breakout_diagnostics(rows: list[dict[str, Any]], lookback: int = 20) -> dict[str, Any]:
    if lookback < 5:
        raise ValueError("lookback must be >= 5")
    if len(rows) < lookback + 1:
        return {"state": "UNKNOWN", "direction": None, "level": None}
    prior = rows[-lookback-1:-1]
    last = rows[-1]
    prior_high = max(float(r["high"]) for r in prior)
    prior_low = min(float(r["low"]) for r in prior)
    high, low, close = float(last["high"]), float(last["low"]), float(last["close"])
    span = max(high - low, 1e-12)
    body_ratio = abs(close - float(last["open"])) / span
    if high > prior_high and close <= prior_high:
        return {"state": "FALSE_BREAKOUT", "direction": "UP", "level": prior_high,
                "body_ratio": round(body_ratio, 3)}
    if low < prior_low and close >= prior_low:
        return {"state": "FALSE_BREAKOUT", "direction": "DOWN", "level": prior_low,
                "body_ratio": round(body_ratio, 3)}
    if close > prior_high and body_ratio >= 0.55:
        return {"state": "CONFIRMED_BREAKOUT", "direction": "UP", "level": prior_high,
                "body_ratio": round(body_ratio, 3)}
    if close < prior_low and body_ratio >= 0.55:
        return {"state": "CONFIRMED_BREAKOUT", "direction": "DOWN", "level": prior_low,
                "body_ratio": round(body_ratio, 3)}
    return {"state": "NO_BREAKOUT", "direction": None, "level": None,
            "body_ratio": round(body_ratio, 3)}


def pullback_diagnostics(rows: list[dict[str, Any]], side: str, atr: float) -> dict[str, Any]:
    if side not in {"BUY", "SELL"} or not _finite(atr) or atr <= 0 or len(rows) < 25:
        return {"state": "UNKNOWN", "touched": False, "reclaimed": False}
    closes = [float(r["close"]) for r in rows]
    e20 = _ema(closes, 20)[-1]
    if e20 is None:
        return {"state": "UNKNOWN", "touched": False, "reclaimed": False}
    recent = rows[-5:-1]
    last, previous = rows[-1], rows[-2]
    if side == "BUY":
        touched = min(float(r["low"]) for r in recent) <= e20 + 0.25 * atr
        reclaimed = (float(last["close"]) > float(last["open"])
                     and float(last["close"]) > float(previous["high"])
                     and float(last["close"]) > e20)
    else:
        touched = max(float(r["high"]) for r in recent) >= e20 - 0.25 * atr
        reclaimed = (float(last["close"]) < float(last["open"])
                     and float(last["close"]) < float(previous["low"])
                     and float(last["close"]) < e20)
    state = "CONFIRMED" if touched and reclaimed else "TOUCH_NOT_RECLAIMED" if touched else "NOT_FOUND"
    return {"state": state, "touched": touched, "reclaimed": reclaimed,
            "ema20": round(float(e20), 8)}


def score_opportunity(*, aligned_frames: int, total_frames: int, structure_ok: bool,
                       trigger_ok: bool, no_fake_breakout: bool, spread_ok: bool,
                       risk_reward_ok: bool) -> dict[str, Any]:
    """Transparent rule score; explicitly not a win probability."""
    if total_frames <= 0 or not 0 <= aligned_frames <= total_frames:
        raise ValueError("invalid frame counts")
    components = {
        "trend_alignment": round(30 * aligned_frames / total_frames),
        "market_structure": 20 if structure_ok else 0,
        "entry_trigger": 20 if trigger_ok else 0,
        "no_false_breakout": 10 if no_fake_breakout else 0,
        "spread": 10 if spread_ok else 0,
        "risk_reward": 10 if risk_reward_ok else 0,
    }
    total = sum(components.values())
    return {"score": total, "components": components,
            "label": "EXPERIMENTAL_TECHNICAL_SCORE_NOT_WIN_PROBABILITY"}


def build_risk_plan(*, side: str, entry: float, atr: float) -> dict[str, Any]:
    if side not in {"BUY", "SELL"} or not _finite(entry) or not _finite(atr) or entry <= 0 or atr <= 0:
        raise ValueError("invalid side, entry or ATR")
    distance = 1.5 * float(atr)
    sign = 1 if side == "BUY" else -1
    stop = float(entry) - sign * distance
    targets = [float(entry) + sign * distance * multiple for multiple in (1, 2, 3)]
    return {"entry_reference": round(float(entry), 8), "stop_loss_reference": round(stop, 8),
            "take_profit_references": [round(x, 8) for x in targets],
            "risk_reward": [1.0, 2.0, 3.0],
            "note": "Reference levels only; not a broker order or guaranteed fill."}


def analyze_opportunity(payload: dict[str, Any]) -> dict[str, Any]:
    """Analyze a candidate only after upstream live readiness is explicitly READY."""
    if not isinstance(payload, dict):
        return _wait("ساختار درخواست معتبر نیست")
    symbol = str(payload.get("symbol", "")).upper().replace("/", "")
    mode = str(payload.get("mode", "SCALP")).upper()
    if symbol not in PIP or mode not in MODE_FRAMES:
        return _wait("نماد یا حالت تحلیل پشتیبانی نمی‌شود")
    readiness = payload.get("readiness")
    if not isinstance(readiness, dict) or readiness.get("modes", {}).get(mode, {}).get("status") != "READY" or readiness.get("signal_eligible") is not True:
        return _wait("تأیید آمادگی زنده و مستقل در دسترس نیست؛ ابتدا باید تمام دروازه‌های داده PASS شوند")
    now = payload.get("now_ms")
    if not isinstance(now, int) or now <= 0:
        return _wait("زمان مرجع معتبر نیست")
    quote = payload.get("quote")
    try:
        bid, ask, qts = float(quote["bid"]), float(quote["ask"]), int(quote["ts"])
        if not (_finite(bid) and _finite(ask)) or bid <= 0 or ask < bid or qts > now or now - qts > 30_000:
            raise ValueError
    except (TypeError, KeyError, ValueError):
        return _wait("قیمت Bid/Ask نامعتبر یا کهنه است")
    spread_pips = (ask - bid) / PIP[symbol]
    if spread_pips > SPREAD_CAP_PIPS[symbol]:
        return _wait("اسپرد از سقف محافظه‌کارانه بیشتر است", spread_pips=round(spread_pips, 3))
    bars = payload.get("bars")
    if not isinstance(bars, dict):
        return _wait("نقشه کندل‌ها موجود نیست")
    checked: dict[str, list[dict[str, Any]]] = {}
    try:
        for tf in MODE_FRAMES[mode]:
            checked[tf] = validate_bars(bars.get(tf), tf, now)
    except Exception as exc:
        return _wait(f"اعتبارسنجی کندل {type(exc).__name__}; فرصت مسدود شد")

    trends = {tf: trend_diagnostics(rows) for tf, rows in checked.items()}
    directions = [v["state"] for v in trends.values()]
    if any(v not in {"BUY", "SELL"} for v in directions) or len(set(directions)) != 1:
        return _wait("روند تایم‌فریم‌های الزامی هم‌جهت نیست", trends=trends)
    side = directions[0]
    base_tf = "M15" if mode == "SCALP" else "H1"
    base = checked[base_tf]
    base_indicators = indicators(base)
    atr = base_indicators.get("atr")
    if not _finite(atr) or float(atr) <= 0:
        return _wait("ATR معتبر محاسبه نشد")
    structure = structure_diagnostics(base)
    breakout = breakout_diagnostics(base)
    pullback = pullback_diagnostics(base, side, float(atr))
    if structure["state"] == "UNKNOWN":
        return _wait("پیوت‌های تأییدشده برای تشخیص ساختار کافی نیستند", structure=structure)
    structure_ok = structure["state"] == ("BULLISH" if side == "BUY" else "BEARISH")
    trigger_ok = pullback["state"] == "CONFIRMED" or (
        breakout["state"] == "CONFIRMED_BREAKOUT" and breakout["direction"] == ("UP" if side == "BUY" else "DOWN")
    )
    fake = breakout["state"] == "FALSE_BREAKOUT"
    entry = ask if side == "BUY" else bid
    plan = build_risk_plan(side=side, entry=entry, atr=float(atr))
    # Reject structurally opposing signals, false breaks and late entries.
    extension = abs(float(base[-1]["close"]) - float(base_indicators["ema20"])) / float(atr)
    if fake:
        return _wait("شکست جعلی در کندل اخیر؛ فرصت رد شد", breakout=breakout)
    if not structure_ok:
        return _wait("ساختار بازار با جهت روند هم‌سو نیست", trends=trends, structure=structure)
    if not trigger_ok:
        return _wait("نه پولبک تأییدشده و نه شکست معتبر وجود ندارد", pullback=pullback, breakout=breakout)
    if extension > 1.0:
        return _wait("قیمت بیش از یک ATR از EMA20 فاصله دارد؛ ورود دیرهنگام", extension_atr=round(extension, 3))
    scored = score_opportunity(aligned_frames=len(directions), total_frames=len(directions),
                               structure_ok=structure_ok, trigger_ok=trigger_ok,
                               no_fake_breakout=not fake, spread_ok=True, risk_reward_ok=True)
    if scored["score"] < 80:
        return _wait("امتیاز فنی آزمایشی به آستانه ۸۰ نرسید", score=scored)
    return {"status": "CANDIDATE", "candidate": {"symbol": symbol, "mode": mode, "side": side,
            "score": scored["score"], "score_details": scored, "trends": trends,
            "structure": structure, "breakout": breakout, "pullback": pullback,
            "spread_pips": round(spread_pips, 3), "risk_plan": plan,
            "invalidation": "با ابطال ساختار/شکست سطح یا منقضی‌شدن قیمت مرجع، نامعتبر است."},
            "signal_eligible": False, "execution_enabled": False,
            "warning": "کاندیدای پژوهشی است؛ امتیاز احتمال برد نیست و هنوز به بک‌تست خارج‌ازنمونه و تأیید عملیاتی نیاز دارد."}
