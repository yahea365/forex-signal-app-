#!/usr/bin/env python3
"""Run offline Step 91-95 historical BID/ASK audit and write JSON/FA report."""
from __future__ import annotations
import json
from pathlib import Path
import bid_ask_backtest_v1 as ba
import forex_dual_research_2y_audit as research
from execution_data_audit_step91_95 import audit_bid_ask_pair, chronological_trade_folds, summarize_execution_trades
from strategy_validation_gate_step86_90 import GatePolicy, evaluate_research_gate

ROOT=Path(__file__).resolve().parent
H=ROOT/'history'
FILES={
 'EUR/USD':('eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv','eurusd-m15-ask-2y.csv'),
 'GBP/USD':('gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv','gbpusd-m15-ask-2y.csv'),
}
COSTS=(0.0,0.2,0.5,1.0) # extra round-turn commission+slippage stress; historical spread already in fills
out={'scope':'offline historical research only','data_audit':{},'strategy_audit':{},
     'cost_scenarios_extra_round_turn_pips':list(COSTS),
     'live_approval':False,'signal_eligible':False,'execution_enabled':False}
for symbol,(bid_name,ask_name) in FILES.items():
    audit=audit_bid_ask_pair(H/bid_name,H/ask_name)
    out['data_audit'][symbol]=audit
    bidask=ba.load_pair(bid_name,ask_name)
    bid=[{'ts':x['ts'],'open':x['b_open'],'high':x['b_high'],'low':x['b_low'],'close':x['b_close']} for x in bidask]
    bid=research.indicators(bid)
    htf={'H1':research.aggregate(bid,60),'H4':research.aggregate(bid,240),'D1':research.aggregate(bid,1440)}
    signals=research.build_signals(bid,htf)
    n=len(bid); train=int(n*research.SPLITS[0]); valid=int(n*(research.SPLITS[0]+research.SPLITS[1]))
    for strat in ('SCALP','SWING'):
        trades_by_cost={cost:ba.run_bidask(bidask,signals,strat,valid,n,extra_cost_pips=cost,reject_gap_crossing=True) for cost in COSTS}
        base=trades_by_cost[0.0]
        stressed=trades_by_cost[0.5]
        folds=chronological_trade_folds(base,6)
        stress_folds=chronological_trade_folds(stressed,6)
        flat=[x for f in folds for x in f]
        flat_stress=[x for f in stress_folds for x in f]
        gate=evaluate_research_gate(fold_returns=folds,cost_scenarios={0.5:flat_stress},
            policy=GatePolicy(min_total_trades=100,min_folds=6,min_positive_folds=5,
                              min_profit_factor=1.20,max_drawdown_pips=150,
                              required_cost_scenario_pips=0.5))
        out['strategy_audit'][f'{symbol} {strat}']={
            'oos_base_spread_included':summarize_execution_trades(base),
            'extra_cost_stress':{str(cost):summarize_execution_trades(trades_by_cost[cost]) for cost in COSTS},
            'six_chronological_oos_trade_folds': [summarize_execution_trades([{'net':v} for v in f]) for f in folds],
            'research_gate':gate,
        }

(ROOT/'STEP91_95_AUDIT_RESULTS.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
lines=['# گزارش مراحل ۹۱ تا ۹۵ — ممیزی داده و هزینه اجرای تاریخی','',
'این گزارش فقط از فایل‌های تاریخی محلی BID/ASK استفاده می‌کند. اتصال زنده، عملکرد بروکر، کمیسیون واقعی، لغزش واقعی، سوآپ و سودآوری آینده را اثبات نمی‌کند. اسپرد تاریخی در شبیه‌سازی با ورود/خروج از سمت اجرایی BID/ASK لحاظ شده؛ هزینه اضافی سناریویی فقط برای کمیسیون/لغزش فرضی است.','',
'## ممیزی کیفیت داده']
for sym,a in out['data_audit'].items():
    s=a['spread_open_pips']
    lines += [f"### {sym}",f"- وضعیت: {a['status']}",f"- ردیف‌های BID/ASK: {a['bid_rows_seen']:,} / {a['ask_rows_seen']:,}",f"- تایم‌استمپ‌های جفت‌شده: {a['matched_timestamps']:,}",f"- تایم‌استمپ‌های مفقود BID/ASK: {a['missing_bid_timestamps']} / {a['missing_ask_timestamps']}",f"- ردیف‌های نامعتبر: BID={a['bid_invalid_rows']}، ASK={a['ask_invalid_rows']}، کندل‌های متقاطع={a['crossed_ohlc_rows']}",f"- اسپرد بازشدن (پیپ): میانه={s['p50']:.3f}، P90={s['p90']:.3f}، P95={s['p95']:.3f}، P99={s['p99']:.3f}، بیشینه={s['max']:.3f}",f"- درصد اسپرد بالاتر از ۲/۵/۱۰ پیپ: {s['over_2_pips_pct']:.2f}% / {s['over_5_pips_pct']:.2f}% / {s['over_10_pips_pct']:.2f}%",f"- شکاف‌های بیش از ۱۵ دقیقه: {a['gap_counts'].get('over_15m',0)}",'']
lines += ['## آزمون خارج از نمونه با BID/ASK و هزینه اضافی','', 'بخش آزمون نهایی زمانی همان ۲۰٪ انتهایی داده است. هیچ پارامتری با این بخش تنظیم نشده. برای جلوگیری از عبور شبیه‌سازی از شکاف زمانی، خروج در شکاف داده اعمال شده است.']
for name,r in out['strategy_audit'].items():
    b=r['oos_base_spread_included']; gate=r['research_gate']
    lines += [f"### {name}",f"- معاملات: {b['trades']} | خالص: {b['net_pips']:+.1f} پیپ | برد: {b['win_rate_pct']}% | PF: {b['profit_factor']} | افت سرمایه: {b['max_drawdown_pips']:.1f} پیپ",'- سناریوهای هزینه اضافی (پیپ/رفت‌وبرگشت): '+ '; '.join(f"{c}: {v['net_pips']:+.1f} پیپ، PF={v['profit_factor']}" for c,v in r['extra_cost_stress'].items()),f"- دروازه پژوهشی با ۰٫۵ پیپ هزینه اضافی: **{gate['status']}**؛ دلایل: {', '.join(gate['reasons']) if gate['reasons'] else 'بدون مانع'}",'']
lines += ['## تصمیم', '**تمام خروجی‌ها پژوهشی‌اند. هیچ استراتژی در این بسته مجوز سیگنال زنده یا معامله ندارد.** اگر دروازه هر استراتژی `RESEARCH_HOLD` باشد، وضعیت محصول باید WAIT بماند. قبل از ادعای عملکرد، باید داده و هزینه‌های واقعی بروکر، لغزش، سوآپ، و paper monitoring زنده بررسی شوند.','', 'فایل ماشینی جزئیات: `STEP91_95_AUDIT_RESULTS.json`.']
(ROOT/'STEP91_95_AUDIT_REPORT_FA.md').write_text('\n'.join(lines),encoding='utf-8')
print('\n'.join(lines))
