"""Compact human-readable research-only report."""
from __future__ import annotations
from datetime import datetime, timezone

def build_report(run_id: int, results: list[dict], context: dict | None=None, backtests: list[dict] | None=None) -> str:
    lines=[f"ELIA FOREX RESEARCH AGENT | Run #{run_id}","حالت: پژوهش و مشاهده؛ بدون معامله خودکار"]
    by_symbol={}
    for item in results: by_symbol.setdefault(item["symbol"],[]).append(item)
    for symbol,items in by_symbol.items():
        lines.append(f"\n{symbol}")
        for item in items:
            facts=item.get("facts",{})
            if item["engine_id"] in {"TECH_SCALP","TECH_SWING","TECH_MULTI_DAY"}:
                summary=f"trend={facts.get('momentum',facts.get('trend','UNKNOWN'))}"
            elif item["engine_id"]=="TECH_REVERSAL":
                summary=f"RSI14={facts.get('rsi14')}"
            elif item["engine_id"]=="FORECAST_STATISTICAL":
                summary=f"n={facts.get('observations')} mean/bar={facts.get('mean_return_per_bar')}"
            else:
                summary=f"status={item['status']}"
            lines.append(f"- {item['engine_id']}: {summary} [{item['evidence_state']}]")
    lines.append("\nهشدار: خروجی‌ها سیگنال معاملاتی یا توصیه ورود نیستند؛ مدل AI تا اعتبارسنجی مستقل غیرفعال است.")
    message="\n".join(lines)
    return message[:4096]
