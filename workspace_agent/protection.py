"""Conservative reversal-risk monitor for ACTIVE swing and multi-day signals.

This module emits human-review alerts only. It never closes or modifies orders.
Only fresh, validated closed candles are considered; stale/missing frames fail closed.
"""
from __future__ import annotations

import hashlib
import json
from statistics import mean
from typing import Any

PIPS = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}
FRAME_MS = {"M15": 15 * 60_000, "H1": 60 * 60_000,
            "H4": 4 * 60 * 60_000, "D1": 24 * 60 * 60_000}


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1)
    value = mean(values[:period])
    for item in values[period:]:
        value = alpha * item + (1 - alpha) * value
    return value


def _rsi(values: list[float], period: int = 14) -> float | None:
    if len(values) <= period:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(0.0, x) for x in changes[-period:]]
    losses = [max(0.0, -x) for x in changes[-period:]]
    up, down = mean(gains), mean(losses)
    if down == 0:
        return 100.0 if up else 50.0
    return 100.0 - 100.0 / (1.0 + up / down)


def _timestamp_ms(value: Any) -> int:
    stamp = int(value)
    return stamp if stamp > 10**12 else stamp * 1000


def _frame_evidence(rows: list[dict], side: str, timeframe: str,
                    now_ms: int) -> dict | None:
    if not isinstance(rows, list) or len(rows) < 60:
        return None
    try:
        last_ms = _timestamp_ms(rows[-1]["ts"])
        if last_ms > now_ms + 60_000 or now_ms - last_ms > FRAME_MS[timeframe] * 3:
            return None
        closes = [float(row["close"]) for row in rows]
        highs = [float(row["high"]) for row in rows]
        lows = [float(row["low"]) for row in rows]
        opens = [float(row["open"]) for row in rows]
        if any(not all(map(lambda x: x > 0 and x < float("inf"), values))
               for values in (closes, highs, lows, opens)):
            return None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None

    fast, slow = _ema(closes, 9), _ema(closes, 21)
    prior_fast = _ema(closes[:-5], 9)
    rsi = _rsi(closes)
    ranges = [max(highs[i] - lows[i],
                  abs(highs[i] - closes[i - 1]),
                  abs(lows[i] - closes[i - 1]))
              for i in range(1, len(rows))]
    atr = mean(ranges[-14:]) if len(ranges) >= 14 else None
    if fast is None or slow is None or prior_fast is None or rsi is None or not atr or atr <= 0:
        return None

    adverse_trend = fast < slow if side == "BUY" else fast > slow
    adverse_slope = fast < prior_fast if side == "BUY" else fast > prior_fast
    adverse_rsi = rsi < 45 if side == "BUY" else rsi > 55
    prior_low, prior_high = min(lows[-21:-1]), max(highs[-21:-1])
    structure_break = closes[-1] < prior_low if side == "BUY" else closes[-1] > prior_high
    body = closes[-1] - opens[-1]
    impulse = (body < -1.2 * atr) if side == "BUY" else (body > 1.2 * atr)

    score = (2 if adverse_trend else 0) + (1 if adverse_slope else 0)
    score += (1 if adverse_rsi else 0) + (2 if structure_break else 0)
    score += (1 if impulse else 0)
    return {
        "timeframe": timeframe, "score": score, "last_close": closes[-1],
        "ema9": fast, "ema21": slow, "rsi14": rsi, "atr14": atr,
        "adverse_trend": adverse_trend, "adverse_slope": adverse_slope,
        "adverse_rsi": adverse_rsi, "structure_break": structure_break,
        "adverse_impulse": impulse, "candle_at_ms": last_ms,
    }


def evaluate_protection_alerts(active_signals: list[dict],
                               bars_by_symbol: dict[str, dict[str, list[dict]]],
                               context: dict | None = None,
                               *, now_ms: int | None = None) -> list[dict]:
    """Evaluate only ACTIVE SWING/MULTI_DAY cards; return deduplicable alert events."""
    import time
    now = int(time.time() * 1000) if now_ms is None else int(now_ms)
    alerts = []
    for signal in active_signals or []:
        if not isinstance(signal, dict):
            continue
        symbol = str(signal.get("symbol") or "").upper()
        horizon = str(signal.get("horizon") or signal.get("cycle") or "").upper()
        side = str(signal.get("direction") or "").upper()
        meta = signal.get("meta_decision") if isinstance(signal.get("meta_decision"), dict) else {}
        meta_state = str(signal.get("meta_state") or meta.get("state") or "").upper()
        if (symbol not in PIPS or horizon not in {"SWING", "MULTI_DAY"}
                or side not in {"BUY", "SELL"} or meta_state != "ACTIVE"):
            continue
        try:
            entry = float(signal["entry"])
            stop = float(signal["stop_loss"])
            signal_id = str(signal["signal_id"]).strip()
            targets = [float(x) for x in signal.get("take_profits", [])]
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if (not signal_id or not entry > 0 or not stop > 0 or not 1 <= len(targets) <= 3
                or (side == "BUY" and stop >= entry) or (side == "SELL" and stop <= entry)):
            continue
        symbol_bars = bars_by_symbol.get(symbol, {})
        timeframes = ("H1", "H4", "D1") if horizon == "MULTI_DAY" else ("M15", "H1", "H4")
        evidence = []
        for tf in timeframes:
            item = _frame_evidence(symbol_bars.get(tf, []), side, tf, now)
            if item:
                evidence.append(item)
        if len(evidence) < 2:
            continue

        score = sum(item["score"] for item in evidence)
        broken_slow_frame = any(item["structure_break"] and item["timeframe"] in {"H4", "D1"}
                                for item in evidence)
        if score < 3:
            continue
        high = score >= 6 and (broken_slow_frame or sum(
            1 for item in evidence if item["adverse_trend"] and item["adverse_slope"]
        ) >= 2)
        latest = max(evidence, key=lambda x: x["candle_at_ms"])
        price = latest["last_close"]
        profit = (price - entry) / PIPS[symbol] * (1 if side == "BUY" else -1)
        touched = [i + 1 for i, target in enumerate(targets)
                   if (price >= target if side == "BUY" else price <= target)]
        if profit > 0:
            action = "REVIEW_FULL_EXIT" if high else "PROTECT_PARTIAL_PROFIT"
            recommendation = ("بررسی بستن کامل و تثبیت سود؛ شواهد برگشت قوی است."
                              if high else "سیو بخشی از سود و بازبینی حدضرر؛ نشانه‌های برگشت در حال تقویت‌اند.")
        else:
            action = "REVERSAL_RISK_WARNING"
            recommendation = "ریسک برگشت برخلاف موقعیت افزایش یافته؛ حدضرر و اعتبار سیگنال را فوراً بازبینی کنید."
        severity = "HIGH" if high else "WARNING"
        reason_codes = sorted({
            code for item in evidence for code, enabled in (
                ("EMA_TREND_OPPOSITION", item["adverse_trend"]),
                ("EMA_SLOPE_OPPOSITION", item["adverse_slope"]),
                ("RSI_MOMENTUM_WEAKENING", item["adverse_rsi"]),
                ("SLOW_TIMEFRAME_STRUCTURE_BREAK", item["structure_break"] and item["timeframe"] in {"H4", "D1"}),
                ("ADVERSE_ATR_IMPULSE", item["adverse_impulse"]),
            ) if enabled
        })
        identity = {"signal_id": signal_id, "action": action, "severity": severity,
                    "reasons": reason_codes, "timeframes": [x["timeframe"] for x in evidence]}
        alert_id = "protect:" + hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()[:32]
        pair_currencies={"EURUSD":{"EUR","USD"},"GBPUSD":{"GBP","USD"},"USDJPY":{"USD","JPY"}}[symbol]
        macro_events=[]
        context=context if isinstance(context,dict) else {}
        for source_name in ("news","economic_indicators"):
            source=context.get(source_name) if isinstance(context.get(source_name),dict) else {}
            events=source.get("events") if isinstance(source.get("events"),list) else []
            for event in events:
                if not isinstance(event,dict) or str(event.get("impact") or event.get("importance") or "").upper()!="HIGH":
                    continue
                currency=str(event.get("currency") or "").upper()
                try:event_at=int(event.get("event_at_ms") or event.get("eventAtMs") or 0)
                except (TypeError,ValueError,OverflowError):continue
                if currency not in pair_currencies or event_at<=0:
                    continue
                if -30*60_000 <= now-event_at <= 60*60_000:
                    macro_events.append({"name":event.get("name") or event.get("eventName"),
                        "currency":currency,"event_at_ms":event_at,"source":source_name})
        dxy=context.get("dxy") if isinstance(context.get("dxy"),dict) else {}
        alerts.append({
            "event_id": alert_id, "signal_id": signal_id, "symbol": symbol,
            "horizon": horizon, "direction": side, "severity": severity,
            "action": action, "recommendation": recommendation,
            "current_price": price, "price_basis": "LAST_VALIDATED_CLOSED_CANDLE",
            "entry": entry, "stop_loss": stop, "take_profits": targets,
            "profit_pips": round(profit, 1),
            "targets_touched": touched, "score": score, "max_score": len(evidence) * 7,
            "reason_codes": reason_codes, "timeframes": evidence,
            "macro_context":{"dxy_valid":bool(dxy.get("valid")),"dxy_value":dxy.get("value") or dxy.get("price") or dxy.get("close"),
                "dxy_source":dxy.get("source"),"nearby_high_impact_events":macro_events[:5],
                "role":"CONTEXT_ONLY_NO_HARD_VETO"},
            "generated_at_ms": now, "evidence_state": "LIVE_CANDLE_REVIEW",
            "execution_enabled": False,
            "disclaimer": "هشدار تحلیلی است؛ بستن یا تغییر معامله فقط با تصمیم کاربر انجام می‌شود.",
        })
    return alerts
