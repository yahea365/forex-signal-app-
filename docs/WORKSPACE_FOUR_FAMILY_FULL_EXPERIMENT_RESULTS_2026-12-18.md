# Four-Family Research — Full Experiment Results (2026-12-18)

## Scope and safety
This report summarizes workflow run [50371172585](https://github.com/yahea365/forex-signal-app-/actions/runs/50371172585), which completed successfully on the isolated research branch. All artifacts are marked research-only; execution is disabled. No production engine, live server, broker configuration, or Railway service was changed. No holdout was used and no method is approved for operational use.

## Full experiment matrix
| Family | Rows | Tested timeframes | Result |
|---|---:|---|---|
| SCALP | 162 | M15 only | 0 configurations robust across all costs |
| SWING | 432 | H4, D1 | 0 configurations robust across all costs |
| MULTI_DAY | 324 | H4, D1 | 0 configurations robust across all costs |
| FUTURE_TURNING_POINT | 288 | H1, H4 | 2 preliminary configurations positive in all folds under all three cost sensitivities, but both fail the minimum-sample gate |

The expanded sweep contains 990 strategy/cost result rows representing 330 symbol/family/timeframe/strategy/parameter groups, evaluated under optimistic, moderate, and stress cost sensitivities and three chronological folds. The statistical stage used fold-specific Newey-West/HAC inference, 400 circular moving-block bootstrap replicates, Holm correction across nine cost-fold testing families, and a minimum of 20 trades per fold for inference.

## Statistical and robustness decisions
- Preliminary sweep: 7/990 result rows had positive net expectancy in all three folds under their individual cost case. This is not a cross-cost or statistical pass.
- Statistical validation: 0/990 single cost-fold statistical passes; 0 cross-cost statistically robust candidates.
- Conservative robustness gate: 0/330 groups passed. Every group is NO_GO_NOT_ROBUST.
- Two reversal leads survived positive expectancy in every fold under all three cost sensitivities:
  - GBPUSD H4 RSI_REVERSAL P3: 16/12/12 trades across the folds; minimum fold count 12.
  - GBPUSD H4 RSI_DIVERGENCE P1: 8/5/9 trades across the folds; minimum fold count 5.
  Both fail the 20-trade-per-fold inference minimum and the 100-trade-per-cost-run sample threshold. They are not validated strategies.
- The gate requires positive net expectancy in every fold under all three costs, at least 5 trades in every fold, and at least 100 trades per cost run. Trade counts are not pooled across cost cases.

## Flat-bar diagnosis: refine the interpretation
The initial raw flat-bar ratio (~15.6%) looked alarming. The UTC weekday analysis changes the likely explanation:
- EURUSD: 9,262 both-side-flat M15 bars; 8,968 occurred on Sunday (96.83% of both-side flats); 294 occurred on weekdays (0.597% of matched bars).
- GBPUSD: 9,265 both-side-flat bars; 8,968 occurred on Sunday (96.79%); 297 occurred on weekdays (0.603% of matched bars).
- The maximum consecutive both-side-flat run was 88 M15 bars for each symbol.
- The diagnostic labels the pattern LIKELY_SUNDAY_MARKET_CLOSURE_PLUS_MINOR_WEEKDAY_MAINTENANCE; provider/session calendar confirmation is still required.

Interpretation: most flat bars are consistent with the normal Sunday FX market closure and should not be treated as ordinary tradable candles. A smaller weekday residual remains unexplained. Do not blanket-delete all flat bars or assume every flat bar is vendor corruption. Next improvement: implement an explicit, source-documented FX session calendar and separately classify Sunday closure, scheduled maintenance, and unexplained weekday flat bars. Keep raw source rows immutable and report retention/exclusion sensitivity.

## Paired-history and timeframe limitations
- Existing history covers EURUSD and GBPUSD only, paired bid/ask M15; each side has 59,352 rows and 106 M15 timestamp gaps.
- Median close spread: EURUSD 0.4 pip, GBPUSD 0.8 pip. P95 close spread: EURUSD 7.3 pips, GBPUSD 14.8 pips.
- No crossed close spreads or malformed OHLC rows were reported in the structural audit.
- SCALP is only an M15 proxy; there is no verified native M1/M5 or tick history in the repository. H4/D1/H1 results are resampled from M15 and are not independent native higher-timeframe feeds.
- USDJPY was downloaded for a one-day public-source probe, but no repository reference series or long-history dataset exists. It remains excluded from the strategy experiments.
- No aligned DXY, timestamped economic-news dataset, broker-specific commission schedule, swap schedule, slippage distribution, or measured execution latency was available. Cost cases are sensitivity assumptions, not verified fills.

## Dukascopy source probe
A pinned dukascopy-node@1.52.0 one-day M1 bid/ask probe for 2026-11-03 passed parsing for EURUSD, GBPUSD, and USDJPY. All six files had zero malformed OHLC rows, zero duplicate timestamps, complete matched bid/ask timestamps, and no crossed open/close quotes. Median/P95 close spreads were EURUSD 0.3/0.7 pips, GBPUSD 0.6/1.3 pips, and USDJPY 0.4/0.9 pips. Each side had one non-one-minute interval; flat rows existed despite zero-volume rows not being present in the export.

Complete contiguous M1 bars aggregated to M15 matched the repository's EURUSD and GBPUSD bid/ask M15 OHLC exactly for 95 overlapping bars per side (zero difference on all four OHLC fields). USDJPY has no repository reference history. This confirms one-day source consistency for EURUSD/GBPUSD, not multi-year completeness or broker equivalence.

## Decision
NO-GO for operational promotion. The experiments completed, but none of the 330 candidate groups passed the conservative gate and no candidate passed statistical validation. The results do not support claiming a high win rate or a reliable trading edge. Keep all four families research-only.

## Next research sequence
1. Add an explicit UTC FX session calendar; isolate Sunday closure from weekday flat bars without mutating raw data.
2. Acquire a multi-month M1/tick bid/ask sample and compare overlapping M15 OHLC/spreads over the entire interval, not one day.
3. Obtain native M5/M1 for SCALP and native H1/H4/D1 where available; do not describe M15 resampling as native data.
4. Obtain broker-specific commissions, swaps, spread distributions and realistic slippage; rerun costs and adverse stop-gap tests.
5. Acquire aligned DXY and timestamped high-impact news data, but treat them as context until independently tested.
6. Freeze a chronological untouched holdout only after the method grid and data-quality rules are pre-registered; apply family-wise correction and independent replication before any approval.

