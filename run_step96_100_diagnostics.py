#!/usr/bin/env python3
"""Run descriptive OOS diagnostics for existing strategies; no optimization."""
from __future__ import annotations
import json
from pathlib import Path
import bid_ask_backtest_v1 as ba
import forex_dual_research_2y_audit as research
from strategy_diagnostics_step96_100 import enrich_oos_trades, diagnose_strategy

ROOT = Path(__file__).resolve().parent
COST_STRESS = 0.5
out = {
    "scope": "offline descriptive OOS diagnostics only",
    "method": "existing frozen signal logic; existing chronological final 20% OOS split",
    "extra_cost_stress_round_turn_pips": COST_STRESS,
    "strategies": {},
    "signal_eligible": False,
    "execution_enabled": False,
    "optimization_performed": False,
}
for symbol, (bid_name, ask_name) in ba.FILES.items():
    paired = ba.load_pair(bid_name, ask_name)
    bid = [{"ts": x["ts"], "open": x["b_open"], "high": x["b_high"],
            "low": x["b_low"], "close": x["b_close"]} for x in paired]
    bid = research.indicators(bid)
    htf = {"H1": research.aggregate(bid, 60), "H4": research.aggregate(bid, 240),
           "D1": research.aggregate(bid, 1440)}
    signals = research.build_signals(bid, htf)
    n = len(bid)
    oos_start = int(n * (research.SPLITS[0] + research.SPLITS[1]))
    for strat in ("SCALP", "SWING"):
        base = ba.run_bidask(paired, signals, strat, oos_start, n,
                             extra_cost_pips=0.0, reject_gap_crossing=True)
        stress = ba.run_bidask(paired, signals, strat, oos_start, n,
                               extra_cost_pips=COST_STRESS, reject_gap_crossing=True)
        enriched = enrich_oos_trades(paired, base)
        stressed_enriched = enrich_oos_trades(paired, stress)
        key = f"{symbol} {strat}"
        out["strategies"][key] = {
            "base_spread_included": diagnose_strategy(enriched),
            "additional_0_5_pip_stress": diagnose_strategy(stressed_enriched),
            "trade_count_preserved_under_stress": len(base) == len(stress),
        }

(ROOT / "STEP96_100_DIAGNOSTICS.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")

lines = [
    "# گزارش مراحل ۹۶ تا ۱۰۰ — تشخیص علت عملکرد استراتژی‌ها",
    "",
    "این بسته پارامترها را بهینه نمی‌کند و آزمون نهایی را برای انتخاب شرایط بهتر جست‌وجو نمی‌کند. فقط معاملات OOS موجود را به‌صورت توصیفی بر اساس جهت، علت خروج، ماه UTC، نشست UTC، مدت نگهداری و اسپرد مشاهده‌شده تفکیک می‌کند.",
    "",
    "## روش",
    "- منطق سیگنال بدون تغییر نگه داشته شد.",
    "- فقط ۲۰٪ انتهایی داده تاریخی به‌عنوان OOS بررسی شد.",
    "- اسپرد BID/ASK تاریخی در قیمت‌های اجرایی حفظ شد.",
    "- سناریوی ۰٫۵ پیپ هزینه اضافی رفت‌وبرگشت، فرضی است و کمیسیون/لغزش واقعی بروکر نیست.",
    "- تفکیک ماه و نشست برای توضیح است، نه برای انتخاب گزینشی بخش‌های سودآور.",
    "",
]
for name, result in out["strategies"].items():
    base = result["base_spread_included"]
    stress = result["additional_0_5_pip_stress"]
    lines += [f"## {name}",
              f"- نتیجه پایه: {base['overall']['trades']} معامله، خالص {base['overall']['net_pips']:+.2f} پیپ، PF={base['overall']['profit_factor']}, افت سرمایه={base['overall']['max_drawdown_pips']:.2f} پیپ.",
              f"- با ۰٫۵ پیپ هزینه اضافی: خالص {stress['overall']['net_pips']:+.2f} پیپ، PF={stress['overall']['profit_factor']}.",
              f"- تفکیک جهت: `{json.dumps(base['by_side'], ensure_ascii=False)}`",
              f"- تفکیک علت خروج: `{json.dumps(base['by_exit_reason'], ensure_ascii=False)}`",
              f"- تفکیک نشست UTC: `{json.dumps(base['by_session_utc'], ensure_ascii=False)}`",
              f"- تفکیک ماه UTC: `{json.dumps(base['by_month_utc'], ensure_ascii=False)}`",
              f"- مدت نگهداری (کندل ۱۵ دقیقه‌ای): `{json.dumps(base['holding_bars_m15'], ensure_ascii=False)}`",
              f"- اسپرد ورودی میانه/بیشینه: {base['entry_spread_pips']['median']} / {base['entry_spread_pips']['max']} پیپ.", ""]
lines += [
    "## تصمیم اجرایی",
    "تمام نتایج این بسته صرفاً تشخیصی و پژوهشی‌اند. هیچ استراتژی در این بسته تأیید نشده است. حتی اگر یک ماه، نشست یا جهت بهتر به نظر برسد، انتخاب آن بر اساس همین OOS ممنوع است؛ چنین کاری داده آزمون را به داده توسعه تبدیل می‌کند.",
    "`signal_eligible=false` و `execution_enabled=false` باقی می‌مانند. گام درست بعدی، طراحی فرضیه تازه فقط روی train/validation، ثبت نسخه و پارامترها، و سپس ارزیابی روی یک بازه forward-paper جدید و دست‌نخورده است.",
    "",
    "فایل ماشینی: `STEP96_100_DIAGNOSTICS.json`.",
]
(ROOT / "STEP96_100_DIAGNOSTICS_REPORT_FA.md").write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))
