"""Adapter from the audited production snapshot to the independent V3 engines."""
from __future__ import annotations
import time
from datetime import datetime, timezone
from typing import Any

try:
    from elia_ai_engine_v3 import Bar, MarketSnapshot, analyze
except ImportError:  # package-style test/import
    from .elia_ai_engine_v3 import Bar, MarketSnapshot, analyze
from signal_engine_v1 import validate_bars, DataError
from market_context_gate_v1 import validate_dxy_context, evaluate_news_context
try:
    from elia_eight_core import attach_eight_core
except ImportError:
    from .elia_eight_core import attach_eight_core
try:
    from news_signal_context_v1 import build_news_signal_context
except ImportError:  # package-style test/import
    from ..news_signal_context_v1 import build_news_signal_context

TIMEFRAMES = {"M5": "m5", "M15": "m15", "H1": "h1", "H4": "h4", "D1": "d1"}


def _news_effect_overlay(event: dict[str, Any], pair: str, now_ms: int) -> dict[str, Any]:
    """Five-minute, observed-only currency effect; never predicts or vetoes a setup."""
    reaction = event.get("reaction") if isinstance(event.get("reaction"), dict) else {}
    event_at = event.get("event_at_ms")
    observed_open = reaction.get("observed_candle_open_ms")
    pair_bias = event.get("pair_bias")
    currency = event.get("currency")
    if (event.get("actual_forecast_available") is not True
            or reaction.get("status") != "measured"
            or not isinstance(event_at, int) or not isinstance(observed_open, int)
            or pair not in ("EURUSD", "GBPUSD")
            or currency not in (("EUR", "USD") if pair == "EURUSD" else ("GBP", "USD"))
            or pair_bias not in ("positive", "negative", "neutral")):
        return {"active": False, "state": "UNVERIFIED", "currency": currency,
                "effect": "UNKNOWN", "reason": "Actual/Forecast یا واکنش کامل M5 تأیید نشده است."}
    confirmed_at = observed_open + 5 * 60_000
    expires_at = confirmed_at + 5 * 60_000
    if now_ms < confirmed_at:
        return {"active": False, "state": "WAITING_CONFIRMATION", "currency": currency,
                "effect": "UNKNOWN", "confirmed_at_ms": confirmed_at,
                "reason": "در انتظار بسته‌شدن کندل واکنش M5."}
    if now_ms >= expires_at:
        return {"active": False, "state": "EXPIRED", "currency": currency,
                "effect": "UNKNOWN", "expires_at_ms": expires_at,
                "reason": "پنجره پنج‌دقیقه‌ای اثر خبر پایان یافته است."}
    direction = str(reaction.get("direction") or "FLAT").upper()
    expected_pair_direction = {"positive": "UP", "negative": "DOWN", "neutral": "FLAT"}[pair_bias]
    if direction != expected_pair_direction:
        effect = "MIXED"
    elif direction == "FLAT":
        effect = "NEUTRAL"
    else:
        currency_up = direction == "UP" if currency in ("EUR", "GBP") else direction == "DOWN"
        effect = "STRENGTHENING" if currency_up else "WEAKENING"
    return {"active": True, "state": "CONFIRMED", "currency": currency,
            "effect": effect, "pair": pair, "pair_reaction": direction,
            "change_pips": reaction.get("change_pips"), "confirmed_at_ms": confirmed_at,
            "expires_at_ms": expires_at,
            "reason": "اثر فقط از Actual/Forecast معتبر و واکنش مشاهده‌شده کندل بسته M5 استخراج شده؛ پیش‌بینی یا محرک مستقل معامله نیست."}

def _bars(snapshot: dict[str, Any], symbol: str, tf: str, now_ms: int) -> list[Bar]:
    raw = (((snapshot.get("bars") or {}).get(symbol) or {}).get(tf))
    try:
        rows = validate_bars(raw, tf, now_ms)
    except (DataError, TypeError, ValueError):
        return []
    return [Bar(time=str(x["ts"]), open=x["open"], high=x["high"],
                low=x["low"], close=x["close"]) for x in rows]

def run_v3(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    now_ms = int(time.time() * 1000)
    if not isinstance(snapshot, dict):
        return {"engine_version":"v4.0","generated_at":datetime.now(timezone.utc).isoformat(),
                "status":"WAIT","reason":"داده بازار دریافت نشده است.","symbols":{},
                "execution_enabled":False}
    quotes = snapshot.get("quotes") if isinstance(snapshot.get("quotes"),dict) else {}
    dxy = snapshot.get("dxy") if isinstance(snapshot.get("dxy"),dict) else {}
    news = snapshot.get("news") if isinstance(snapshot.get("news"),dict) else {}
    dxy_ok, dxy_reason = validate_dxy_context(dxy, now_ms)
    dxy_trend = str(dxy.get("trend","")).upper()
    # Never derive a usable macro bias from an unvalidated/stale DXY payload.
    dxy_bias = (1.0 if dxy_trend == "SELL" else
                -1.0 if dxy_trend == "BUY" else 0.0) if dxy_ok else None
    out = {}
    for symbol in ("EURUSD","GBPUSD"):
        q = quotes.get(symbol) if isinstance(quotes.get(symbol),dict) else {}
        try:
            bid, ask, qts = float(q["bid"]), float(q["ask"]), int(q["ts"])
            age = max(0.0,(now_ms-qts)/1000.0)
        except (KeyError,TypeError,ValueError,OverflowError):
            bid,ask,age = 0.0,0.0,1e9
        news_ok, news_reason, news_state = evaluate_news_context(news,symbol,now_ms)
        bars = {tf:_bars(snapshot,symbol,tf,now_ms) for tf in TIMEFRAMES}
        news_context = build_news_signal_context(
            news, symbol, (snapshot.get("bars") or {}).get(symbol, {}), now_ms)
        # Select the most recent verified high-impact release. Explicit,
        # event-specific currency semantics are required for fundamental bias;
        # raw actual-vs-forecast numbers are never guessed to be bullish/bearish.
        recent_events = [x for x in news_context.get("events", [])
                         if x.get("impact") == "high" and isinstance(x.get("event_at_ms"), int)
                         and 0 <= (now_ms - x["event_at_ms"]) / 60000 <= 24*60]
        recent_events.sort(key=lambda x: x["event_at_ms"], reverse=True)
        latest_event = recent_events[0] if recent_events else {}
        # Fundamental direction is usable only after Actual/Forecast are
        # verified as published and the first complete post-release M5 bar
        # has been measured. Previous remains exposed for event-specific context.
        actual_verified = latest_event.get("actual_forecast_available") is True
        pair_bias = latest_event.get("pair_bias") if actual_verified else None
        news_bias = (1.0 if pair_bias == "positive" else
                     -1.0 if pair_bias == "negative" else None)
        reaction = latest_event.get("reaction", {})
        reaction_measured = isinstance(reaction, dict) and reaction.get("status") == "measured"
        reaction_direction = reaction.get("direction") if reaction_measured else None
        news_reaction_bias = (1.0 if reaction_direction == "UP" else
                              -1.0 if reaction_direction == "DOWN" else None)
        event_at = latest_event.get("event_at_ms")
        news_age = max(0.0, (now_ms - event_at) / 60000) if isinstance(event_at, int) else None
        # Event timing is retained as context, never used as a blind signal veto.
        event_at_ms = news_state.get("event_at_ms") if isinstance(news_state, dict) else None
        event_minutes = (int(round((event_at_ms - now_ms) / 60000))
                         if isinstance(event_at_ms, int) else None)
        market = MarketSnapshot(symbol=symbol,bid=bid,ask=ask,
            m5=bars["M5"],m15=bars["M15"],h1=bars["H1"],h4=bars["H4"],d1=bars["D1"],
            dxy_bias=dxy_bias,news_risk=1.0 if not news_ok else 0.0,
            event_minutes=event_minutes, news_bias=news_bias,
            news_reaction_bias=news_reaction_bias, news_event_age_minutes=news_age,
            news_event_name=str(latest_event.get("name") or ""),
            data_age_seconds=age,source=str(q.get("source","unknown")))
        result = analyze(market)
        # Bind every emitted setup to the exact closed candle used by its
        # execution horizon. Never use a still-forming provider candle for
        # lifecycle identity or duplicate suppression.
        execution_tf = {"SCALP": "M5", "SWING": "H1",
                        "MULTI_DAY": "H4", "REVERSAL": "M15"}
        for signal in result.get("signals", []):
            horizon = str(signal.get("engine") or "").upper()
            used_bars = bars.get(execution_tf.get(horizon, ""), [])
            if used_bars:
                try:
                    closed_ts = int(used_bars[-1].time)
                    signal["signal_candle_ts_ms"] = closed_ts
                    signal["signal_id"] = f"{symbol}:{horizon}:{signal.get('direction')}:{closed_ts}"
                except (TypeError, ValueError):
                    # An unparseable candle identity must not be fabricated.
                    signal["signal_candle_ts_ms"] = None
                    signal["signal_id"] = None
        result["news_research_context"] = news_context
        result["news_effect_overlay"] = _news_effect_overlay(latest_event, symbol, now_ms)
        # DXY and verified event context influence scores and rationale in the
        # technical engines, but neither a pre/post-release timer nor missing
        # macro data can blanket-disable otherwise valid local setups.
        context_warnings=[]
        if not dxy_ok: context_warnings.append(dxy_reason or "زمینه DXY معتبر نیست")
        if not news_ok: context_warnings.append(news_reason or "وضعیت خبر معتبر نیست")
        if context_warnings:
            result["context_warnings"]=context_warnings
            brain=result.get("predictive_brain")
            if isinstance(brain,dict):
                brain["macro_context_complete"]=False
                brain["context_warnings"]=context_warnings
                brain["label"]=(brain.get("label","") + " · زمینه کلان ناقص است؛ توافق فنی مستقل است").strip(" ·")
        # Expose exactly which macro inputs influenced each signal. They can
        # modestly strengthen/weaken a setup but never manufacture its trigger.
        for sig in result.get("signals", []):
            direction = sig.get("direction")
            dxy_aligned = None
            if dxy_ok and direction in ("BUY", "SELL"):
                dxy_aligned = ((direction == "BUY" and dxy_bias > 0) or
                               (direction == "SELL" and dxy_bias < 0)) if dxy_bias else None
            sig["fundamental_context"] = {
                "dxy_trend": dxy_trend if dxy_ok else "UNKNOWN",
                "dxy_alignment": dxy_aligned,
                "calendar_status": news_state.get("status", "unknown"),
                "calendar_source": news.get("source") if news_ok else None,
                "news_pair_bias": pair_bias if pair_bias in ("positive", "negative", "neutral") else "unavailable",
                "measured_m5_reaction": reaction if isinstance(reaction, dict) else {},
                "macro_alignment_score": sig.get("macro_alignment_score"),
                "role": "weighted_context_not_a_standalone_entry_trigger"
            }
        result["context"]={"dxy_ready":dxy_ok,"dxy_reason":dxy_reason,
                           "news_ready":news_ok,"news_state":news_state,
                           "fundamental_context_ready":bool(dxy_ok and news_ok),
                           "quote_age_seconds":round(age,1),"price_source":q.get("source")}
        out[symbol]=result
    eight_core_summary = attach_eight_core(
        out, snapshot,
        {"ready": dxy_ok, "trend": dxy_trend if dxy_ok else "UNKNOWN",
         "source": dxy.get("source") if dxy_ok else None, "reason": dxy_reason},
        {symbol: {"ready": bool((out.get(symbol, {}).get("context") or {}).get("news_ready")),
                  "state": (out.get(symbol, {}).get("context") or {}).get("news_state", {}),
                  "source": news.get("source"),
                  "reason": (out.get(symbol, {}).get("blocked_reasons") or [None])[0]}
         for symbol in out},
    )
    signals=sum(len(x.get("signals",[])) for x in out.values())
    return {"engine_version":"v4.0","ensemble_version":"elia-eight-core-v1","eight_core":eight_core_summary,"generated_at":datetime.now(timezone.utc).isoformat(),
            "status":"SIGNALS" if signals else "WAIT","symbols":out,
            "summary":{"signals":signals,"waiting":8-signals},
            "execution_enabled":False,
            "note":"هشت هسته به ارکستراتور متصل‌اند: چهار موتور فنی، دو موتور پیش‌بینی پژوهشی و دو موتور زمینه DXY/اخبار. پیش‌بینی‌های پژوهشی رأی سیگنال نیستند و تا کالیبراسیون صرفاً اطلاعاتی‌اند."}
