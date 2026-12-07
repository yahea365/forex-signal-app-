#!/usr/bin/env python3
"""Conservative signal evaluator v2 with MACD, market structure and S/R checks.
No broker connection and no order execution. Wraps the v1 safety gates.
"""
from __future__ import annotations
from typing import Any
from signal_engine_v1 import analyze as analyze_v1, validate_bars, _wait
from market_context_v1 import macd_state, market_structure, false_breakout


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
    result['reasons'] = result.get('reasons', []) + [
        'MACD بررسی شد', 'ساختار سقف‌ها و کف‌ها بررسی شد',
        'زون‌های حمایت و مقاومت بر اساس پیوت‌های تأییدشده و ATR بررسی شدند',
        'تعامل پولبک با زون حمایت/مقاومت بررسی شد', 'شکست جعلی بررسی شد'
    ]
    if context['countertrend_vs_local_structure'] or context['macd_opposes_signal']:\n        result['score'] = max(70, int(result.get('score',70))-5)\n        result['warnings'] = result.get('warnings', []) + ['معامله خلاف زمینه ساختار/مومنتوم محلی است؛ حجم و ریسک کمتر در نظر گرفته شود']\n    result['score_note'] = 'امتیاز داخلی فنی است و احتمال آماری برد محسوب نمی‌شود.'
    return result


if __name__ == '__main__':
    import json, sys
    print(json.dumps(analyze(json.load(sys.stdin)), ensure_ascii=False, indent=2))
