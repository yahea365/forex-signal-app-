# ELIA Workspace — Four-Family Research Roadmap
Date: 2026-12-18
Branch: research/workspace-four-family-lab-20261218
Scope: isolated Workspace research only. Never change live ELIA QUANT signal logic, production app, execution, Railway services, or broker settings.

## Research objective
Find the smallest stable, interpretable strategy per signal family that shows repeatable positive **net** expectancy and a useful win rate across unseen chronological data and realistic cost scenarios. Do not maximize win rate in isolation: a high hit rate with oversized losses is not a good system. Prefer fewer rules, fewer parameters, lower turnover, and stable performance over a large indicator stack.

## Four independently researched families
1. SCALP — short holding time / quick movement capture.
2. SWING — intraday-to-several-session pullbacks and trend continuation.
3. MULTI_DAY — larger timeframe trend or range expansion with wider holding window.
4. FUTURE_TURNING_POINT — reversal / turning-point research, including identifying potential local tops/bottoms. Reversal calls are probabilistic and must not be marketed as exact future tops or bottoms.

Research and approve one family at a time. No family borrows its winner from another without a separate hypothesis and evaluation.

## Existing workspace inventory (verified from branch)
- Research-only Python backtest, indicator/price-action sweep, robustness gate, raw history quality audit and GitHub Actions workflow exist.
- Available input currently documented: M15 paired bid/ask CSV for EURUSD and GBPUSD.
- Higher timeframes are resampled only from complete, contiguous M15 buckets.
- The script does not have verified M1/M5 data, USDJPY paired prices, aligned DXY, timestamped economic-news events, broker-specific costs, tick volume, latency or live broker quote capture.
- Historical files end in early December 2026; therefore today's late-session conditions cannot be inferred from this file alone. Any live-session observation must be timestamped, source-labeled and kept separate from historical backtest results.
- Existing report found a high flat-bar fraction (~15.6%); raw provider provenance and the reason for these bars remain unresolved. They must not be silently removed or called valid/invalid market data without evidence.

## Required data before claims
- Raw source, download time, vendor, symbol, timeframe, timezone, timestamp unit, bid/ask convention, file hash, coverage gaps and revisions recorded in a manifest.
- Real M1/M5 bid/ask for scalp; M15/H1 for swing; H4/D1 or appropriate multi-day data for longer horizon; exact aligned timestamps.
- Verify pip size, precision, tick value, spread behavior and contract/market hours for every symbol; USDJPY remains excluded until verified.
- Broker-specific commission, spread, slippage distribution, swap/financing, and rejected/requoted order assumptions. Until available, label all cost runs as sensitivity, not reality.
- Preserve missing/flat/holiday candles and report them. A cleaning rule must be justified, versioned and tested for bias.

## Sequential experiment protocol (family-by-family)
For each family, finish and record each stage before opening the next family:
1. **Hypothesis register:** small set of plausible, falsifiable price-action/market-structure hypotheses. Predeclare direction, setup, entry timing, exit, stop, target, time limit, session and invalidation; define expected rationale and what would disprove it.
2. **Data QA:** provenance, duplicate/invalid OHLC, missing intervals, flat-bar rate/streaks, bid/ask matching, crossed quotes, spread percentiles and symbol/timeframe coverage. Block results when unresolved data defects could materially bias them.
3. **Simple baseline:** one interpretable model, no indicator pile-up; next-bar execution after closed-bar signal, bid/ask side-aware fills, no lookahead, no same-bar optimistic TP/SL handling.
4. **Controlled alternatives:** change one factor at a time (setup, trend/context filter, volatility/session filter, exit/stop/target, max spread, holding limit). Keep parameter count low and record every tested variant including losers.
5. **Chronological walk-forward:** tune only in past segments; evaluate later segments. Use nested walk-forward for selection and a locked untouched holdout only after research choices are frozen. Never use holdout to keep tuning.
6. **Costs and execution:** repeat identical signals under optimistic/moderate/stress costs; use actual bid/ask spread, commission, slippage, swap and gaps where available. Stress spread, slippage, delay, stop gaps and event/rollover conditions.
7. **Metrics:** win rate with uncertainty interval, net expectancy/trade, gross/net profit factor, trade count, average win/loss, payoff ratio, drawdown and duration, exposure, tail loss, cost share, stability by fold, month/session/regime, and benchmark comparison. Check whether win rate is statistically distinguishable from baseline and whether net edge survives costs.
8. **Complexity penalty:** prefer a simple strategy with similar or better OOS expectancy. Require ablation: each added filter must demonstrably improve unseen net results without crippling sample size. Reject redundant/fragile features.
9. **Decision gate:** Data PASS, statistical PASS, temporal/OOS PASS, economic/cost PASS, and execution realism PASS. Missing any gate => RESEARCH_ONLY. A shortlist is not approval.
10. **Record and freeze:** store config, input hash, code commit, random seeds if any, all fold/cost metrics, adverse results, decision and rationale in durable JSON/Markdown. Keep rejected tests for audit. Select at most one provisional champion per family, then confirm on locked holdout and shadow/live observations; still no live order routing without separate authorization.

## Current session / live observation
- The user notes the market is near the end of the session and may be less directional. Treat this as a possible low-liquidity/transition regime, not an ideal tuning target and not evidence for a high win rate.
- Record current observation separately: UTC/local time, symbol, bid/ask, session, spread, volatility, event context and signal/entry/exit outcome. Do not mix a tiny live sample into historical backtest statistics.
- This environment currently exposes GitHub repository data and code tools, but no authenticated broker/MT terminal, tick feed, economic calendar API or market-data connector. No claim is made that live quote or connected account data was fetched. Additional external services require an actual supported connection or supplied data.

## Planned order
1. Complete test/CI repair and run data quality audit; document unresolved provenance.
2. SCALP: acquire/validate M1/M5 and compare simple momentum, micro pullback, breakout and mean-reversion hypotheses; test spread/latency sensitivity first.
3. SWING: test trend-pullback vs breakout and minimal context filters on H1/M15; verify session and overnight cost effects.
4. MULTI_DAY: test simple H4/D1 trend continuation/range expansion, lower trade count and swap/gap sensitivity.
5. FUTURE_TURNING_POINT: test reversal hypotheses last with strict hindsight-bias checks; define turns as zones/probabilities, not exact pivots.
6. Cross-family comparison only after each family has its own locked validation; compare net edge, drawdown, stability, complexity and frequency.
7. Keep all four research-only until every acceptance gate and independent review passes.

## Current status
- No strategy is validated or approved.
- No live deployment, production engine change or order execution is authorized by this roadmap.
- Target is reliable positive net expectancy and high, sustainable hit rate; no numeric win-rate guarantee is scientifically supportable before data and out-of-sample results.


## Frequency-versus-quality frontier — run 50376849861

The full workflow completed successfully on 2026-12-18. It produced 666 diagnostic rows:
- SCALP: 126
- SWING: 180
- MULTI_DAY: 144
- FUTURE_TURNING_POINT: 216

Across all family/configuration/cost rows, 11 showed positive expectancy in every observed fold, but none met the minimum trade-count and stability requirements for promotion. Zero rows achieved the predeclared target-frequency coverage threshold (at least 50% of observed market days in the target range). No candidate is approved.

Important family observations from the moderate sensitivity case:
- SCALP: only 3 rows had positive mean fold expectancy; none was positive in all three folds. The best observed frequency configuration in this dataset averaged about 5.1 candidate signal bars/day and reached 15 on only a tiny fraction of days. This is M15 history, not M1/M5 scalp evidence; the requested 15–20/day cannot be validated from this input.
- SWING: 9 rows had positive mean fold expectancy, but none was positive in all three folds. H4 candidates sometimes produced several signals/day, but this does not establish 3–5 high-quality executable trades/day.
- MULTI_DAY: 6 rows had positive mean fold expectancy, but none was positive in all three folds. The tested M15-resampled H4/D1 universe is not yet a full multi-year independently sourced H4/D1 dataset.
- FUTURE_TURNING_POINT: a small number of configurations were positive in all folds, but the strongest-looking examples had only six trades. This is insufficient to estimate a reliable reversal hit rate.

The run's 666 rows are research configurations, not 666 independent strategies or trades. Signal frequency is a raw closed-bar candidate count, not the number of broker-executable trades. The run did not use a locked untouched holdout and cannot approve a production strategy.

Artifacts are attached to GitHub Actions run 50376849861: signal_frequency_frontier.json, family-specific research reports, statistical validation, robustness gate, and source/data audits.


## ادامه ممیزی و ارتقای ابزارهای Workspace

- اصلاح هم‌ترازی cross-asset: بازده پس از gap حذف می‌شود تا بازده چندکندلی با بازده تک‌کندلی جفت نشود.
- افزودن دو ویژگی تشخیصی به لایه بازار: Efficiency Ratio 20 و نسبت نوسان تحقق‌یافته 5/20. هنوز هیچ‌یک به‌عنوان فیلتر سیگنال تأیید نشده‌اند.
- توسعه Dukascopy M1 probe به بازه 2026-10-01 تا 2026-12-01 و تولید فایل‌های کامل و پیوسته M5/M15/H1/H4/D1 برای هر دو سمت Bid/Ask.
- تجمیع تنها زمانی انجام می‌شود که تمام دقیقه‌های bucket موجود و متوالی باشند؛ داده ناقص حذف می‌شود، نه اینکه با مقدار مصنوعی تکمیل شود.
- CI اجرای جدید در حال دریافت داده و آزمایش است؛ تا پایان jobها و بررسی artifactها، پوشش چند هفته‌ای و نتیجه آزمایش M1 را PASS اعلام نمی‌کنیم.
