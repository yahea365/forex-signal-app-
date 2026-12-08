#!/usr/bin/env python3
"""Conservative signal evaluator v2 with MACD, market structure and S/R checks.
No broker connection and no order execution. Wraps the v1 safety gates.
"""
from __future__ import annotations
from typing import Any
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

    # SCALP timing guard: keep M5 as a light confirmation layer, not a blanket
    # direction veto. Only block when M5 shows a strong, measurable reversal
    # against the M15 setup; mild disagreement remains a warning.
    micro_reversal = False
    if mode == 'SCALP':
        try:
            m5_rows = validate_bars(bars.get('M5'), 'M5', now)
            m5_stats = indicators(m5_rows)
            m5_side = trend(m5_rows)
            side_hint = result.get('side')
            micro_reversal = (
                (side_hint == 'BUY' and m5_side == 'SELL'
                 and m5_stats.get('adx') is not None and m5_stats['adx'] >= 18
                 and m5_stats.get('rsi') is not None and m5_stats['rsi'] <= 43)
                or
                (side_hint == 'SELL' and m5_side == 'BUY'
                 and m5_stats.get('adx') is not None and m5_stats['adx'] >= 18
                 and m5_stats.get('rsi') is not None and m5_stats['rsi'] >= 57)
            )
            result['micro_context'] = {
                'timeframe': 'M5', 'trend': m5_side,
                'rsi': None if m5_stats.get('rsi') is None else round(m5_stats['rsi'], 2),
                'adx': None if m5_stats.get('adx') is None else round(m5_stats['adx'], 2),
                'opposes_signal': m5_side in ('BUY', 'SELL') and m5_side != side_hint,
                'strong_reversal': micro_reversal,
            }
        except Exception:
            # M5 is already required by v1 for scalp; if diagnostics fail, do
            # not invent a veto or fabricate a direction.
            result['micro_context'] = {'timeframe': 'M5', 'trend': 'UNKNOWN',
                                       'opposes_signal': False, 'strong_reversal': False}
        if micro_reversal:
            return _wait('مومنتوم M5 به‌طور قوی خلاف جهت اسکالپ است؛ منتظر آرام‌شدن حرکت بمانید') | {
                'micro_context': result['micro_context']
            }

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
    if context['macd_opposes_signal'] and not context['countertrend_vs_local_structure']:
        return _wait('مومنتوم MACD هنوز خلاف جهت ورود است؛ منتظر تأیید پولبک بمانید') | {'market_context': context}
    if fake['detected'] and ((side == 'BUY' and fake['direction'] == 'UP') or (side == 'SELL' and fake['direction'] == 'DOWN')):
        return _wait('احتمال شکست جعلی در جهت سیگنال شناسایی شد') | {'market_context': context}

    entry = float(result['entry'])
    atr = float(result['indicators']['ATR'])
    sr = context['structure']
    support_zones = sr.get('support_zones') or []
    resistance_zones = sr.get('resistance_zones') or []
    nearest_support = support_zones[0] if support_zones else None
    nearest_resistance = resistance_zones[0] if resistance_zones else None
    if side == 'BUY' and sr.get('resistance') is not None and (float(sr['resistance']) - entry) < 0.5 * atr:
        return _wait('مقاومت نزدیک است و فضای کافی تا هدف وجود ندارد') | {'market_context': context}
    if side == 'SELL' and sr.get('support') is not None and (entry - float(sr['support'])) < 0.5 * atr:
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
            if touched and not reclaimed:
                return _wait('پولبک به حمایت رسیده اما بازپس‌گیری سطح تأیید نشده است') | {'market_context': context | {'pullback': pullback}}
    elif side == 'SELL' and nearest_resistance:
        zone = nearest_resistance
        touched = max(float(b['high']) for b in recent) >= float(zone['lower']) - 0.15 * atr
        reclaimed = float(rows[-1]['close']) < float(zone['lower'])
        near = float(zone.get('distance_atr') or 99) <= 0.75
        if near:
            pullback = {'side': side, 'zone': zone, 'touch': touched, 'reclaim': reclaimed,
                        'status': 'CONFIRMED' if touched and reclaimed else 'TOUCH_WITHOUT_RECLAIM' if touched else 'ZONE_NEARBY_NOT_TOUCHED'}
            if touched and not reclaimed:
                return _wait('پولبک به مقاومت رسیده اما رد قیمت و بازپس‌گیری نزولی تأیید نشده است') | {'market_context': context | {'pullback': pullback}}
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
    if context['countertrend_vs_local_structure'] or context['macd_opposes_signal']:
        result['score'] = max(70, int(result.get('score',70))-5)
        result['warnings'] = result.get('warnings', []) + ['معامله خلاف زمینه ساختار/مومنتوم محلی است؛ حجم و ریسک کمتر در نظر گرفته شود']
    if mode == 'SCALP' and result.get('micro_context', {}).get('opposes_signal'):
        result['score'] = max(70, int(result.get('score', 70)) - 3)
        result['warnings'] = result.get('warnings', []) + ['جهت M5 با اسکالپ همسو نیست؛ ورود با احتیاط بیشتری ارزیابی شود']
    result['signal_candle_ts'] = int(rows[-1]['ts'])
    result['score_note'] = 'امتیاز داخلی فنی است و احتمال آماری برد محسوب نمی‌شود.'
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
