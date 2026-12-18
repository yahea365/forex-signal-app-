"""Compact human-readable research-only report."""
from __future__ import annotations

def build_report(run_id: int, results: list[dict], context: dict | None=None, backtests: list[dict] | None=None, app_scan_result: dict | None=None, workspace_cards: list[dict] | None=None) -> str:
    lines=[f"ELIA FOREX RESEARCH AGENT | Run #{run_id}","حالت: پژوهش و مشاهده؛ بدون معامله خودکار"]
    by_symbol={}
    for item in results:
        by_symbol.setdefault(item["symbol"],[]).append(item)
    for symbol,items in by_symbol.items():
        lines.append(f"\n{symbol}")
        for item in items:
            facts=item.get("facts",{})
            if item["engine_id"] in {"TECH_SCALP","TECH_SWING","TECH_MULTI_DAY"}:
                summary=f"trend={facts.get('momentum',facts.get('trend','UNKNOWN'))}"
            elif item["engine_id"]=="TECH_REVERSAL":
                summary=f"RSI14={facts.get('rsi14')}"
            elif item["engine_id"]=="FORECAST_STATISTICAL":
                summary=f"OOS_n={facts.get('oos_samples')} MAE={facts.get('oos_mae')} beats_zero={facts.get('beats_zero_return_mae')}"
            elif item["engine_id"]=="CONTEXT_DXY":
                summary=f"DXY={facts.get('value')} valid={facts.get('valid')} (context only)"
            elif item["engine_id"]=="CONTEXT_NEWS_MACRO":
                summary=f"HIGH_news={facts.get('high_impact_news_count',0)} HIGH_macro={facts.get('high_impact_indicator_count',0)} (context only)"
            elif item["engine_id"]=="AUTONOMOUS_RESEARCH_DIRECTOR":
                hypotheses=facts.get("research_hypotheses") if isinstance(facts.get("research_hypotheses"),list) else []
                summary=f"روش‌های تأییدشده={facts.get('validated_candidate_registry_count',0)} · ابزارهای ساخته‌شده={facts.get('generated_research_tool_count',0)} · مقادیر محاسبه‌شده={facts.get('evaluated_research_tool_value_count',0)} · فرضیه‌های تازه={len(hypotheses)} · فعال‌سازی زنده غیرفعال"
            elif item["engine_id"]=="DAILY_FOUR_FAMILY_AUDIT":
                summary=f"تاریخ={facts.get('audit_day')} · سیگنال‌های بررسی‌شده={facts.get('signals_audited',0)} · سشن‌های بررسی‌شده={len(facts.get('session_reports') or {})} · پیشنهادهای پژوهشی={len(facts.get('proposals') or [])} · بدون تغییر زنده"
            else:
                summary=f"status={item['status']}"
            lines.append(f"- {item['engine_id']}: {summary} [{item['evidence_state']}]")
    intelligence = [x for x in results if str(x.get("engine_id", "")).startswith("MARKET_INTELLIGENCE_")]
    if intelligence:
        lines.append("\nهوش بازار چندتایم‌فریمی (تشخیصی؛ بدون رأی معاملاتی):")
        for item in intelligence:
            facts = item.get("facts") if isinstance(item.get("facts"), dict) else {}
            if item.get("engine_id") == "MARKET_INTELLIGENCE_PRICE_ACTION":
                lines.append(f"- {item.get('symbol')}: پوشش={','.join(facts.get('available_timeframes', [])) or 'ناموجود'} · هم‌جهتی={facts.get('multi_timeframe_alignment', 'UNKNOWN')}")
            elif item.get("engine_id") == "MARKET_INTELLIGENCE_CROSS_ASSET":
                lines.append(f"- همبستگی بین‌ارزی {item.get('horizon')}: نمادها={','.join(facts.get('symbols', []))} · فقط زمان‌های مشترک")
            elif item.get("engine_id") == "MARKET_INTELLIGENCE_CONTEXT_COVERAGE":
                lines.append(f"- DXY={facts.get('dxy_status')} · اخبار HIGH={facts.get('high_impact_news_count', 0)} · شاخص HIGH={facts.get('high_impact_macro_count', 0)}")
                lines.append("- فیدهای متصل‌نشده صفر فرض نمی‌شوند؛ تا دریافت منبع معتبر UNKNOWN می‌مانند.")

    if context:
        dxy=context.get("dxy") if isinstance(context.get("dxy"),dict) else {}
        news=context.get("news") if isinstance(context.get("news"),dict) else {}
        macro=context.get("economic_indicators") if isinstance(context.get("economic_indicators"),dict) else {}
        lines.append("\nزمینه کلان فقط با رویدادهای پراثر:")
        lines.append(f"- DXY: {dxy.get('value',dxy.get('price','نامشخص'))} · منبع: {dxy.get('source','نامشخص')}")
        for title,source in (("اخبار HIGH",news),("شاخص‌های اقتصادی HIGH",macro)):
            events=source.get("events") if isinstance(source.get("events"),list) else []
            lines.append(f"- {title}: {len(events)} رویداد")
            for event in events[:3]:
                if isinstance(event,dict):
                    name=event.get("name") or event.get("eventName") or "Economic release"
                    currency=event.get("currency") or "USD"
                    lines.append(f"  · {currency}: {name} | actual={event.get('actual','—')} forecast={event.get('forecast','—')} previous={event.get('previous','—')}")
        lines.append("- اخبار و DXY نقش زمینه‌ای دارند؛ رأی سخت برای حذف سیگنال نیستند.")

    if app_scan_result:
        lines.append("\nاسکن موتور اصلی ELIA QUANT:")
        summary=app_scan_result.get("summary") if isinstance(app_scan_result.get("summary"),dict) else {}
        audit=app_scan_result.get("audit") if isinstance(app_scan_result.get("audit"),dict) else {}
        lines.append(f"- نسخه موتور: {app_scan_result.get('engine_version','UNKNOWN')} · سیگنال فعال: {summary.get('signals',0)} · رویداد جدید ثبت‌شده: {audit.get('new_signal_events',0)}")
        cards=app_scan_result.get("signal_cards") if isinstance(app_scan_result.get("signal_cards"),list) else []
        for signal in cards:
            if not isinstance(signal,dict):
                continue
            symbol=str(signal.get("symbol") or "UNKNOWN")
            side=str(signal.get("direction") or "WAIT")
            if side not in {"BUY","SELL"}:
                continue
            decimals=3 if symbol=="USDJPY" else 5
            def price(value):
                try: return f"{float(value):.{decimals}f}"
                except (TypeError,ValueError,OverflowError): return "—"
            targets=" / ".join(price(x) for x in (signal.get("take_profits") or []))
            lines.append(
                f"\n{symbol} · {signal.get('horizon','—')} · {side}"
                f"\nورود: {price(signal.get('entry'))} · حدضرر: {price(signal.get('stop_loss'))}"
                f"\nاهداف: {targets or '—'} · امتیاز فنی: {signal.get('score','—')}"
                f"\nوضعیت: {signal.get('meta_state','ACTIVE')} · هیچ سفارش خودکاری اجرا نمی‌شود."
            )
        if app_scan_result.get("execution_enabled") is not False:
            lines.append("- هشدار: وضعیت اجرای خودکار در پاسخ اسکن به‌طور صریح غیرفعال تأیید نشد.")

    if workspace_cards:
        lines.append("\nچهار خروجی مستقل ELIA WORKSPACE AGENT (پژوهشی؛ نه سیگنال ورود):")
        for card in workspace_cards:
            facts = card.get("facts") or {}
            lines.append(
                f"- {card.get('card_type')} · {card.get('symbol')} · {card.get('status')}"
                f" · وضعیت شواهد: {card.get('evidence_state')} · تصمیم: {card.get('decision')}"
            )
            if facts.get("trend") or facts.get("momentum"):
                lines.append(f"  روند: {facts.get('trend', facts.get('momentum'))}")
            if facts.get("rsi14") is not None:
                lines.append(f"  RSI14: {facts.get('rsi14')}")
            if facts.get("last_close") is not None:
                lines.append(f"  آخرین قیمت بسته‌شدن: {facts.get('last_close')}")
            candidate=facts.get("candidate") if isinstance(facts.get("candidate"),dict) else None
            if candidate:
                lines.append(
                    f"  نامزد نوع چهارم RESEARCH ONLY: {candidate.get('direction')} "
                    f"entry={candidate.get('entry')} SL={candidate.get('stop_loss')} "
                    f"TP={candidate.get('take_profits')}"
                )
                lines.append("  این نامزد تأییدشده یا مجاز برای معامله نیست؛ اجرای خودکار غیرفعال است.")
        lines.append("این کارت‌ها هنوز مجوز ارسال سیگنال معاملاتی یا ورود تأییدشده ندارند.")

    if backtests:
        lines.append("\nارزیابی تاریخی baseline (فقط پژوهشی):")
        for item in backtests:
            lines.append(f"- {item['symbol']} {item['timeframe']}: {item['status']} trades={item.get('trades',0)} expectancy_pips={item.get('net_expectancy_pips')}")
    lines.append("\nهشدار: سیگنال‌های ACTIVE موتور اصلی و نامزدهای نوع چهارم با برچسب RESEARCH_ONLY ممکن است ارسال شوند؛ کارت‌های پژوهشی سیگنال تأییدشده نیستند و هیچ سفارش خودکاری اجرا نمی‌شود.")
    return "\n".join(lines)[:4096]
