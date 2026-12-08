#!/usr/bin/env python3
"""Conservative signal evaluator v2 with MACD, market structure and S/R checks.
No broker connection and no order execution. Wraps the v1 safety gates.
"""
from __future__ import annotations
from typing import Any
import math
from signal_engine_v1 import analyze as analyze_v1, validate_bars, _wait, indicators, trend, atr_adx
from market_context_v1 import macd_state, market_structure, false_breakout, _pivots


def analyze(payload: dict[str, Any]) -> dict[str, Any]:
    result = analyze_v1(payload)
    mode = str(payload.get('mode', 'SCALP')).upper()
    tf = 'M15' if mode == 'SCALP' else 'H1'
    now = payload.get('now_ms')
    # Fail closed: a base-engine SIGNAL must never bypass the additional
    # market-context gates when candles are missing, malformed, or stale.
    try:
        bars = payload.get('bars')
        if not isinstance(bars, dict):
            return _wait('ساختار داده کندل‌ها معتبر نیست')
        rows = validate_bars(bars.get(tf), tf, now)
        macd = macd_state(rows)
        structure_ctx = market_structure(rows)
        breakout = false_breakout(rows)
        if not isinstance(macd, dict) or not isinstance(structure_ctx, dict) or not isinstance(breakout, dict):
            return _wait('محاسبه زمینه بازار خروجی معتبر نداد')
        context = {
            'timeframe': tf,
            'macd': macd,
            'structure': structure_ctx,
            'false_breakout': breakout,
        }
    except Exception as exc:
        # Do not leak exception details to the user-facing signal; retain a
        # concise diagnostic reason for logs/UI and block the signal.
        return _wait(f'تحلیل زمینه بازار کامل نشد؛ سیگنال مسدود شد ({type(exc).__name__})')
    result['market_context'] = context
    if result.get('status') != 'SIGNAL':
        return result

    side = result['side']
    macd = context['macd']['state']
    structure = context['structure'].get('state', 'UNKNOWN')
    fake = context['false_breakout']
    if structure == 'UNKNOWN':
        return _wait('ساختار بازار برای تأیید جهت سیگنال کافی نیست') | {'market_context': context}
    # Countertrend scalps are valid setups. MACD and local structure are
    # confluence/score context, not absolute direction gates.
    context['countertrend_vs_local_structure'] = (
        (structure == 'BEARISH' and side == 'BUY') or
        (structure == 'BULLISH' and side == 'SELL')
    )
    context['macd_opposes_signal'] = macd in ('BUY','SELL') and macd != side
    # MACD disagreement is a timing/quality penalty, not a hard veto:
    # valid pullback setups may form before MACD fully turns.
    if fake['detected'] and ((side == 'BUY' and fake['direction'] == 'UP') or (side == 'SELL' and fake['direction'] == 'DOWN')):
        return _wait('احتمال شکست جعلی در جهت سیگنال شناسایی شد') | {'market_context': context}

    entry = float(result['entry'])
    atr = float(result['indicators']['ATR'])
    rsi_value = float(result.get('indicators', {}).get('RSI', 50))
    base_indicators = indicators(rows)
    ema_extension = (abs(float(rows[-1]['close']) - float(base_indicators['ema20'])) / atr
                     if atr > 0 and base_indicators.get('ema20') is not None else float('inf'))
    extension_limit = 1.35 if mode == 'SWING' else 1.45
    if ema_extension > extension_limit:
        return _wait(f'ورود دیرهنگام: فاصله قیمت از EMA20 برابر {ema_extension:.2f} ATR است') | {'market_context': context}
    trends = result.get('trends') or {}
    if mode == 'SWING':
        # Swing entries are continuation trades: both H4 and D1 must agree.
        if any(trends.get(tf) != side for tf in ('H4', 'D1')):
            return _wait('جهت H4 و D1 با سوئینگ هم‌جهت نیست؛ ورود خلاف روند بزرگ‌تر مسدود شد') | {'market_context': context}
        if ((side == 'SELL' and rsi_value <= 35) or (side == 'BUY' and rsi_value >= 65)):
            return _wait('مومنتوم سوئینگ به ناحیه فرسودگی نزدیک شده؛ از ورود دیرهنگام خودداری شود') | {'market_context': context}
    elif mode == 'SCALP':
        opposing = sum(1 for tf in ('H1', 'H4') if trends.get(tf) in ('BUY', 'SELL') and trends.get(tf) != side)
        if opposing == 2:
            return _wait('هر دو تایم‌فریم بالاتر خلاف جهت اسکالپ هستند؛ ورود مسدود شد') | {'market_context': context}
    sr = context['structure']
    support_zones = sr.get('support_zones') or []
    resistance_zones = sr.get('resistance_zones') or []
    nearest_support = support_zones[0] if support_zones else None
    nearest_resistance = resistance_zones[0] if resistance_zones else None
    if side == 'BUY' and sr.get('resistance') is not None and (float(sr['resistance']) - entry) < 0.25 * atr:
        return _wait('مقاومت نزدیک است و فضای کافی تا هدف وجود ندارد') | {'market_context': context}
    if side == 'SELL' and sr.get('support') is not None and (entry - float(sr['support'])) < 0.25 * atr:
        return _wait('حمایت نزدیک است و فضای کافی تا هدف وجود ندارد') | {'market_context': context}

    # Describe whether the recent pullback interacted with a meaningful S/R zone.
    # This is confluence information; an absent zone does not fabricate a level or block by itself.
    recent = rows[-5:]
    pullback = {'side': side, 'zone': None, 'touch': False, 'reclaim': False, 'status': 'NO_NEARBY_ZONE'}
    if side == 'BUY' and nearest_support:
        zone = nearest_support
        touched = min(float(b['low']) for b in recent) <= float(zone['upper']) + 0.15 * atr
        reclaimed = float(rows[-1]['close']) > float(zone['upper'])
        near = float(zone.get('distance_atr') or 99) <= 0.75
        if near:
            pullback = {'side': side, 'zone': zone, 'touch': touched, 'reclaim': reclaimed,
                        'status': 'CONFIRMED' if touched and reclaimed else 'TOUCH_WITHOUT_RECLAIM' if touched else 'ZONE_NEARBY_NOT_TOUCHED'}
            # Keep the opportunity visible but record the missing reclaim for a score penalty.
    elif side == 'SELL' and nearest_resistance:
        zone = nearest_resistance
        touched = max(float(b['high']) for b in recent) >= float(zone['lower']) - 0.15 * atr
        reclaimed = float(rows[-1]['close']) < float(zone['lower'])
        near = float(zone.get('distance_atr') or 99) <= 0.75
        if near:
            pullback = {'side': side, 'zone': zone, 'touch': touched, 'reclaim': reclaimed,
                        'status': 'CONFIRMED' if touched and reclaimed else 'TOUCH_WITHOUT_RECLAIM' if touched else 'ZONE_NEARBY_NOT_TOUCHED'}
            # Keep the opportunity visible but record the missing rejection for a score penalty.
    context['pullback'] = pullback
    context['nearest_support'] = nearest_support
    context['nearest_resistance'] = nearest_resistance

    # Confirmed swing pivots (right=3) are used as structural references;
    # the newest three candles cannot be treated as confirmed pivots.
    pivot_highs, pivot_lows = _pivots(rows, left=3, right=3)
    latest_pivot_high = pivot_highs[-1][1] if pivot_highs else None
    latest_pivot_low = pivot_lows[-1][1] if pivot_lows else None
    recent_low = min((p for i,p in pivot_lows if i >= len(rows)-18), default=None)
    recent_high = max((p for i,p in pivot_highs if i >= len(rows)-18), default=None)
    pivot_retest = False
    if side == 'BUY' and nearest_support:
        pivot_retest = (min(float(b['low']) for b in recent) <= float(nearest_support['upper']) + 0.15*atr
                        and float(rows[-1]['close']) > float(nearest_support['upper']))
    elif side == 'SELL' and nearest_resistance:
        pivot_retest = (max(float(b['high']) for b in recent) >= float(nearest_resistance['lower']) - 0.15*atr
                        and float(rows[-1]['close']) < float(nearest_resistance['lower']))

    # Structural stop: behind the most recent confirmed swing low/high.
    # Reject abnormally tight/wide pivot stops and retain ATR fallback.
    pivot_stop = None
    if side == 'BUY' and recent_low is not None:
        candidate = float(recent_low) - 0.20*atr
        distance = entry - candidate
        if 0.80*atr <= distance <= 2.80*atr:
            pivot_stop = candidate
    elif side == 'SELL' and recent_high is not None:
        candidate = float(recent_high) + 0.20*atr
        distance = candidate - entry
        if 0.80*atr <= distance <= 2.80*atr:
            pivot_stop = candidate
    if pivot_stop is not None:
        result['stop_loss'] = round(pivot_stop, 5)
        risk = abs(entry - pivot_stop)
        direction = 1 if side == 'BUY' else -1
        result['take_profits'] = [round(entry + direction*risk*r, 5) for r in (1, 2, 3)]

    context['pivot_points'] = {
        'latest_confirmed_high': None if latest_pivot_high is None else round(float(latest_pivot_high), 5),
        'latest_confirmed_low': None if latest_pivot_low is None else round(float(latest_pivot_low), 5),
        'stop_reference': 'PIVOT' if pivot_stop is not None else 'ATR_FALLBACK',
    }
    context['pullback']['pivot_retest'] = pivot_retest
    context['pullback']['ema20'] = result.get('context', {}).get('pullback', {}).get('ema20', False)
    context['pullback']['ema50'] = result.get('context', {}).get('pullback', {}).get('ema50', False)
    result['reasons'] = result.get('reasons', []) + [
        'MACD بررسی شد', 'ساختار سقف‌ها و کف‌ها بررسی شد',
        'پیوت‌های تأییدشده و نواحی حمایت/مقاومت بررسی شدند',
        'پولبک EMA20/EMA50 و بازپس‌گیری کندل بررسی شد',
        'Retest پیوت/حمایت/مقاومت و شکست جعلی بررسی شد',
        'حد ضرر پشت آخرین پیوت معتبر یا با فاصله ATR تنظیم شد'
    ]
    score_penalty = 0
    if context['countertrend_vs_local_structure']:
        score_penalty += 5
    if context['macd_opposes_signal']:
        score_penalty += 4
    if pullback.get('status') == 'TOUCH_WITHOUT_RECLAIM':
        score_penalty += 5
        result['warnings'] = result.get('warnings', []) + ['بازپس‌گیری ناحیه حمایت/مقاومت هنوز کامل نیست؛ ورود ریسک زمانی بیشتری دارد']
    higher_tf_conflicts = sum(1 for tf, value in (result.get('trends') or {}).items()
                               if tf in ('H1', 'H4', 'D1') and value in ('BUY', 'SELL') and value != side)
    if mode == 'SCALP' and higher_tf_conflicts == 1:
        score_penalty += 6
    if score_penalty:
        result['score'] = max(0, int(result.get('score',70))-score_penalty)
        result['warnings'] = result.get('warnings', []) + ['زمینه محلی یا مومنتوم کاملاً هم‌سو نیست؛ امتیاز با جریمه واقعی کاهش یافت']
    if int(result.get('score', 0)) < 72:
        return _wait('امتیاز فنی پس از اعمال جریمه‌های ریسک به حداقل پذیرش نرسید') | {'market_context': context, 'score': int(result.get('score', 0))}
    result['market_context']['score_adjustments'] = {
        'countertrend_penalty': 5 if context['countertrend_vs_local_structure'] else 0,
        'macd_opposition_penalty': 4 if context['macd_opposes_signal'] else 0,
        'unconfirmed_reclaim_penalty': 5 if pullback.get('status') == 'TOUCH_WITHOUT_RECLAIM' else 0,
    }
    # Reject targets that are immediately obstructed by the nearest structural level.
    final_risk = abs(float(result.get('entry', 0)) - float(result.get('stop_loss', 0)))
    first_target = (result.get('take_profits') or [None])[0]
    if not math.isfinite(final_risk) or final_risk <= 0 or first_target is None:
        return _wait('ساختار ورود و حد ضرر برای محاسبه ریسک معتبر نیست') | {'market_context': context}
    if side == 'BUY' and sr.get('resistance') is not None:
        room = float(sr['resistance']) - entry
        if 0 < room < final_risk * 1.05:
            return _wait('مقاومت پیش از هدف اول قرار دارد؛ فضای سود کافی نیست') | {'market_context': context}
    if side == 'SELL' and sr.get('support') is not None:
        room = entry - float(sr['support'])
        if 0 < room < final_risk * 1.05:
            return _wait('حمایت پیش از هدف اول قرار دارد؛ فضای سود کافی نیست') | {'market_context': context}
    result['score_note'] = 'امتیاز داخلی فنی است و احتمال آماری برد محسوب نمی‌شود.'
    result['strategy_version'] = 'signal-engine-v2.1'
    result['signal_candle_ts_ms'] = int(rows[-1]['ts'])
    result['signal_id'] = f"{result.get('symbol', payload.get('symbol', ''))}:{mode}:{side}:{int(rows[-1]['ts'])}"
    return result


if __name__ == '__main__':
    import json, sys
    print(json.dumps(analyze(json.load(sys.stdin)), ensure_ascii=False, indent=2))


def swing_risk_monitor(snapshot: dict[str, Any] | None,
                       scan_result: dict[str, Any],
                       now_ms: int | None = None) -> list[dict[str, Any]]:
    """Produce advisory-only swing reversal/strong-trend alerts from closed H1/H4/D1 candles."""
    import time
    from signal_engine_v1 import DataError
    now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("bars"), dict):
        return []
    symbols = scan_result.get("symbols") if isinstance(scan_result, dict) else None
    if not isinstance(symbols, dict):
        return []
    alerts: list[dict[str, Any]] = []
    for symbol in ("EURUSD", "GBPUSD"):
        symbol_bars = snapshot["bars"].get(symbol)
        if not isinstance(symbol_bars, dict):
            continue
        try:
            checked = {tf: validate_bars(symbol_bars.get(tf), tf, now_ms)
                       for tf in ("H1", "H4", "D1")}
            stats = {}
            for tf, rows in checked.items():
                ind = indicators(rows)
                atrs, adxs = atr_adx(rows)
                adx_now = adxs[-1] if adxs else None
                adx_old = adxs[-6] if len(adxs) >= 6 else None
                macd = macd_state(rows)
                stats[tf] = {
                    "ind": ind, "trend": trend(rows), "macd": macd.get("state"),
                    "adx_rising": adx_now is not None and adx_old is not None and adx_now > adx_old,
                    "adx": adx_now,
                    "extension": (abs(ind["close"] - ind["ema20"]) / ind["atr"]
                                  if ind.get("atr") and ind.get("ema20") is not None else None),
                    "last": rows[-1], "previous": rows[-2],
                }
        except (DataError, TypeError, ValueError, KeyError):
            # Missing/stale candles must never create a reversal or add-size alert.
            continue

        swing = ((symbols.get(symbol) or {}).get("SWING") or {})
        side = swing.get("side") if swing.get("status") == "SIGNAL" else None
        if side not in ("BUY", "SELL"):
            h4, d1 = stats["H4"]["trend"], stats["D1"]["trend"]
            side = h4 if h4 in ("BUY", "SELL") and h4 == d1 else None
        if side not in ("BUY", "SELL"):
            continue

        opposite = "SELL" if side == "BUY" else "BUY"
        saturation_levels = [stats[tf]["ind"].get("rsi") for tf in ("H4", "D1")]
        saturated = any(
            value is not None and (value >= 72 if side == "BUY" else value <= 28)
            for value in saturation_levels
        )
        reversal_tfs = []
        for tf, item in stats.items():
            ind, last, prev = item["ind"], item["last"], item["previous"]
            opposite_close = (ind.get("close", 0) < ind.get("ema20", float("inf"))
                              if side == "BUY" else
                              ind.get("close", 0) > ind.get("ema20", float("-inf")))
            macd_reversal = item["macd"] == opposite and opposite_close
            candle_reversal = (
                last["close"] < last["open"] and last["close"] < prev["low"]
                if side == "BUY" else
                last["close"] > last["open"] and last["close"] > prev["high"]
            )
            if item["trend"] == opposite or macd_reversal or candle_reversal:
                reversal_tfs.append(tf)

        higher_tf_confirmation = any(tf in reversal_tfs for tf in ("H4", "D1"))
        if saturated and len(reversal_tfs) >= 2 and higher_tf_confirmation:
            alerts.append({
                "id": f"{symbol}:SWING:REVERSAL:{side}:{','.join(sorted(reversal_tfs))}",
                "type": "REVERSAL_STOP",
                "symbol": symbol, "mode": "SWING", "side": side,
                "title": "هشدار برگشت روند سوئینگ",
                "message": f"اشباع و نشانه‌های برگشت در {', '.join(reversal_tfs)} دیده شد؛ معاملات سوئینگ جدید در جهت {side} متوقف شود.",
                "message_en": "Swing trend reversal risk detected. Stop opening new trades in the current direction.",
                "action": "STOP_NEW_SWING_TRADES",
                "timeframes": reversal_tfs,
                "rsi_h4": stats["H4"]["ind"].get("rsi"),
                "rsi_d1": stats["D1"]["ind"].get("rsi"),
                "execution_enabled": False,
            })
            continue

        # A scale-up suggestion is deliberately much stricter than a normal signal.
        aligned = all(stats[tf]["trend"] == side for tf in ("H1", "H4", "D1"))
        higher_strength = all(
            stats[tf]["adx"] is not None and stats[tf]["adx"] >= 22
            and stats[tf]["adx_rising"] for tf in ("H4", "D1")
        )
        not_extended = all(
            stats[tf]["extension"] is not None and stats[tf]["extension"] <= 1.5
            for tf in ("H4", "D1")
        )
        rsi_ok = all(
            stats[tf]["ind"].get("rsi") is not None and
            (45 <= stats[tf]["ind"]["rsi"] <= 68 if side == "BUY"
             else 32 <= stats[tf]["ind"]["rsi"] <= 55)
            for tf in ("H4", "D1")
        )
        if swing.get("status") == "SIGNAL" and aligned and higher_strength and not_extended and rsi_ok:
            alerts.append({
                "id": f"{symbol}:SWING:ADD_SIZE:{side}",
                "type": "STRONG_TREND_SIZE_REVIEW",
                "symbol": symbol, "mode": "SWING", "side": side,
                "title": "روند قدرتمند سوئینگ",
                "message": "روند در H1 و H4 و D1 هم‌جهت و قدرت آن در حال افزایش است؛ افزایش محدود و مرحله‌ای حجم را فقط با حفظ سقف ریسک کل و محاسبه دوباره حجم بر اساس حد ضرر بررسی کنید.",
                "message_en": "Strong multi-timeframe swing trend. Consider only a gradual size review while keeping total account risk capped.",
                "action": "REVIEW_POSITION_SIZE",
                "timeframes": ["H1", "H4", "D1"],
                "adx_h4": round(float(stats["H4"]["adx"]), 2),
                "adx_d1": round(float(stats["D1"]["adx"]), 2),
                "execution_enabled": False,
            })
    return alerts
