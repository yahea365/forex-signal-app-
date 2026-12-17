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
            else:
                summary=f"status={item['status']}"
            lines.append(f"- {item['engine_id']}: {summary} [{item['evidence_state']}]")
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
        lines.append("\\nچهار خروجی مستقل ELIA WORKSPACE AGENT (پژوهشی؛ نه سیگنال ورود):")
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
        lines.append("این کارت‌ها هنوز مجوز ارسال سیگنال معاملاتی یا ورود تأییدشده ندارند.")

    if backtests:
        lines.append("\nارزیابی تاریخی baseline (فقط پژوهشی):")
        for item in backtests:
            lines.append(f"- {item['symbol']} {item['timeframe']}: {item['status']} trades={item.get('trades',0)} expectancy_pips={item.get('net_expectancy_pips')}")
    lines.append("\nهشدار: فقط سیگنال‌های ACTIVE موتور ELIA QUANT ارسال می‌شوند؛ موتورهای پژوهشی OBSERVE_ONLY هستند و هیچ سفارش خودکاری اجرا نمی‌شود.")
    return "\n".join(lines)[:4096]
