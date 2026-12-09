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
        # Only a verified, timestamped high-impact event is a hard entry
        # blocker. Missing/partial DXY or calendar data is surfaced as a
        # context warning and must not erase independent technical setups.
        event_minutes = None
        event_at_ms = news_state.get("event_at_ms") if isinstance(news_state, dict) else None
        if news_state.get("status") == "blocked":
            # A confirmed high-impact event with no reliable clock (e.g. an
            # all-day release) remains blocked conservatively for this scan.
            event_minutes = (int(round((event_at_ms - now_ms) / 60000))
                             if isinstance(event_at_ms, int) else 0)
        market = MarketSnapshot(symbol=symbol,bid=bid,ask=ask,
            m5=bars["M5"],m15=bars["M15"],h1=bars["H1"],h4=bars["H4"],d1=bars["D1"],
            dxy_bias=dxy_bias,news_risk=1.0 if not news_ok else 0.0,
            event_minutes=event_minutes,
            data_age_seconds=age,source=str(q.get("source","unknown")))
        result = analyze(market)
        # Attach timestamp-verified economic release surprises and measured
        # first closed M5 reaction as a shadow fundamental overlay. This does
        # not create direction or change the technical engine's score.
        result["news_research_context"] = build_news_signal_context(
            news, symbol, (snapshot.get("bars") or {}).get(symbol, {}), now_ms)
        # Context providers are independent from technical setup generation.
        # Keep their health visible without converting missing context into a
        # blanket technical veto. Verified high-impact event windows are
        # already enforced by the technical engine via event_minutes.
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
        # Fundamental/macro context is shown explicitly per signal. It is
        # informational and never manufactures a trade or overrides the
        # technical setup; DXY/news validity is reported independently; only a verified high-impact event blocks entry.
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
                "role": "context_only_not_a_trade_vote"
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
