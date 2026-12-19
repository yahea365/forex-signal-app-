# Four-Family Research — Flat-Bar and Performance Evidence Review

Date: 2026-12-18  
Branch: `research/workspace-four-family-lab-20261218`  
Evidence run: [GitHub Actions run 50366101558](https://github.com/yahea365/forex-signal-app-/actions/runs/50366101558)

## Scope and guardrails
All work is isolated research only. `execution_enabled=false`. No ELIA QUANT live engine, production app, Railway service, broker setting, signal stream, or order execution was modified. A green CI workflow validates code execution, not a trading edge. No strategy is approved.

## 1. Raw history audit
Each symbol has 59,352 bid rows and 59,352 ask rows, with 59,352 matched timestamps.
- Malformed rows: 0 in all four files.
- Duplicate timestamps: 0.
- Invalid OHLC rows: 0.
- Non-M15 intervals: 106 per file.
- Crossed bid/ask close observations: 0.
- Coverage: 2024-12-01 through 2026-12-04 (UTC timestamp bounds).

Observed spread:
| Pair | Median close spread | 95th percentile close spread |
|---|---:|---:|
| EURUSD | 0.40 pip | 7.30 pips |
| GBPUSD | 0.80 pip | 14.80 pips |

These are historical dataset observations, not broker-executable spread guarantees.

## 2. Flat-bar diagnostic
The paired diagnostic found:
| Pair | Flat Bid | Flat Ask | Both sides flat at matched timestamp | Share of matched rows |
|---|---:|---:|---:|---:|
| EURUSD | 9,266 | 9,265 | 9,262 | 15.605% |
| GBPUSD | 9,269 | 9,274 | 9,265 | 15.610% |

Only 4 EURUSD timestamps were bid-only flat and 3 ask-only flat; GBPUSD had 4 bid-only and 9 ask-only flat timestamps. Thus nearly all flat observations coincide on both sides.

Additional findings:
- Maximum consecutive paired flat streak: 88 M15 bars (22 hours), for both pairs.
- Paired flat streaks longer than four bars: 109 for each pair.
- 96.8% of paired flat observations occur on Sunday; 89.0% of Sunday rows are flat on both sides. Counts are 420 per UTC hour from 00:00 through 20:59 and 148 at 21:00, matching the expected weekly closure/reopen profile. Remaining paired flats are concentrated on Wednesday/Thursday.
- The diagnostic cannot identify whether these are valid no-change intervals, forward-filled quotes, provider construction, or bad records. UTC-hour counts alone are not proof of cause.

**Interpretation:** the dominant Sunday flats are consistent with market closure, not general feed corruption. Including closed-market bars can distort indicator state and holding-period counts; excluding all weekday flats could still remove valid observations. Keep both treatment sensitivities and separately investigate the smaller Wednesday/Thursday maintenance pattern.

## 3. Baseline four-family results
The baseline produced 216 experiment rows (54 per family). No row met the baseline all-fold-positive candidate condition.

Best reported mean walk-forward expectancy in each family was not sufficient for approval:
| Family | Best mean fold expectancy in the report | Why it still fails |
|---|---:|---|
| SCALP (M15 proxy) | -0.594 pips | Negative mean; folds negative |
| SWING (H1 resampled proxy) | -0.385 pips | Negative mean; at least one fold negative |
| MULTI_DAY (H4 resampled proxy) | +3.063 pips | One fold -6.98 pips |
| FUTURE_TURNING_POINT (H1 resampled proxy) | +7.437 pips | One fold -2.48 pips |

Positive average expectancy does not offset a losing chronological fold. Results are especially preliminary because H1/H4 are resampled from M15 rather than native provider candles.

## 4. Indicator and price-action sweep
The sweep produced 360 rows. Five rows were positive in all three folds within a single cost run:
- EURUSD / MULTI_DAY / ADX_DI_TREND / P1: optimistic and moderate sensitivity cases.
- GBPUSD / MULTI_DAY / MACD_TREND / P1 and P3: optimistic sensitivity.
- GBPUSD / FUTURE_TURNING_POINT / RSI_REVERSAL / P2: optimistic sensitivity.

These are preliminary fold-level observations, not validated candidates. Some runs have fewer than the required 100 trades per cost scenario. More importantly, the strict gate checked 120 parameter groups over 3 cost scenarios × 3 folds and returned **0 robust candidates**. No strategy survives the full current robustness gate.

Focused SCALP runner: 126 rows; zero runs were positive in all three folds. This is M15 proxy evidence only, not a genuine M1/M5 scalp result.

## 5. Next controlled experiment: flat-bar treatment
A new explicit `include_flat` alignment option has been added. Default behavior remains the historical exclusion path; the new sensitivity mode retains source OHLC values unchanged. Tests cover both behaviors and source immutability.

A dedicated experiment completed in [CI run 50366566789](https://github.com/yahea365/forex-signal-app-/actions/runs/50366566789), comparing both treatments for all four families and both pairs using the same baseline signal definitions, timeframe proxies, cost sensitivity scenarios and chronological folds.

| Pair | Treatment | Aligned M15 rows | SCALP best mean expectancy | SWING | MULTI_DAY | REVERSAL | Positive all-fold rows |
|---|---|---:|---:|---:|---:|---:|---:|
| EURUSD | Exclude flat | 50,083 | -0.594 | -0.385 | +3.063 | +7.437 | 0 |
| EURUSD | Retain flat | 59,352 | -0.217 | -0.924 | +2.041 | +4.169 | 0 |
| GBPUSD | Exclude flat | 50,074 | -1.073 | -1.259 | -3.400 | +0.852 | 0 |
| GBPUSD | Retain flat | 59,352 | -0.801 | -1.959 | +0.476 | +0.455 | 0 |

The table reports each family’s best mean fold expectancy from the initial sensitivity run (SCALP M15, SWING H1, MULTI_DAY H4, reversal H1); positive averages still failed at least one fold. A corrected multi-timeframe grid now tests SWING and MULTI_DAY at H4/D1 and reversal at H1/H4; its full rerun is tracked separately. The treatment changes the apparent expectancy materially, but neither version produces a candidate positive across all folds. The comparison must be interpreted as sensitivity, not proof that either treatment is correct.

## 6. Important limitations still open
- No verified native M1/M5 source: genuine scalp performance is untested.
- No verified native H1/H4/D1 source; higher timeframes are resampled from M15.
- No USDJPY history; USDJPY remains excluded.
- No broker-specific commission, swap, slippage, latency, or fill calibration.
- No aligned DXY, news, or rates data.
- No final untouched chronological holdout.
- No block-bootstrap confidence intervals, multiple-testing correction, or formal Probability of Backtest Overfitting assessment yet.
- The current ADX/DI, RSI and ATR calculations are research implementations and need formula-level parity checks against reference definitions before any production-like interpretation.



## 8. Statistical uncertainty and multiple-testing screen
A fold-level statistical screen was completed first in [CI run 50366871463](https://github.com/yahea365/forex-signal-app-/actions/runs/50366871463), then rerun on the expanded timeframe grid in [CI run 50367262915](https://github.com/yahea365/forex-signal-app-/actions/runs/50367262915). It uses per-trade net returns, Newey-West/HAC one-sided inference, circular moving-block percentile confidence intervals (400 resamples), and Holm correction within each cost-scenario × chronological-fold family.

Expanded-grid results:
- Sweep rows analyzed: 630 across 210 symbol/family/timeframe/strategy/parameter groups.
- Timeframe proxies: SCALP M15; SWING H4/D1; MULTI_DAY H4/D1; FUTURE_TURNING_POINT H1/H4.
- Preliminary positive-in-all-fold rows within one cost scenario: 9 (some duplicate H4 signal hypotheses are represented in both SWING and MULTI_DAY).
- Cross-cost robustness candidates: 0 of 210.
- Statistical-screen passes after multiple-testing correction: 0 of 630 rows.
- Focused SCALP runner: 126 rows; 0 positive across all folds.

The preliminary positive rows do not survive the complete cross-cost/sample gates. The result reinforces the no-go decision. HAC p-values use an asymptotic normal approximation and bootstrap intervals are finite-resample sensitivity estimates; this is not a substitute for an untouched final holdout or independent provider/broker data.

## 9. Timeframe coverage correction
A subsequent code review found the first exploratory sweep had used H1 as the swing proxy. The research grid has now been expanded to use H4 and D1 proxies for SWING and MULTI_DAY, and H1/H4 for FUTURE_TURNING_POINT; SCALP remains M15-only because M1/M5 source history is unavailable. The robustness and statistical grouping keys now include timeframe, so H4 and D1 results cannot be incorrectly pooled. The expanded indicator sweep and its statistical/robustness screens completed in run 50367262915. A subsequent workflow change now runs each family independently (SCALP, SWING, MULTI_DAY, FUTURE_TURNING_POINT) and is being validated in [CI run 50367416540](https://github.com/yahea365/forex-signal-app-/actions/runs/50367416540); the per-family runner outputs from that run are still pending.

## 10. Independent per-family runner results
All four focused runners completed in [CI run 50367416540](https://github.com/yahea365/forex-signal-app-/actions/runs/50367416540):
| Family | Rows | Cost-specific all-fold-positive rows | Cross-cost robust groups |
|---|---:|---:|---:|
| SCALP (M15 proxy) | 126 | 0 | 0 |
| SWING (H4/D1 proxies) | 288 | 5 | 0 |
| MULTI_DAY (H4/D1 proxies) | 216 | 5 | 0 |
| FUTURE_TURNING_POINT (H1/H4 proxies) | 216 | 1 | 0 |

The cost-specific positive counts are not cross-cost approvals. None of the candidate groups had all three cost assumptions positive in every fold while also meeting the 100-trade-per-cost-run requirement. D1 produced very large apparent mean expectancy in a few configurations, but those configurations had only 1–3 trades in total; they are sample-starved and must be rejected, not celebrated.

Illustrative H4 swing/multi-day rows showed positive means under optimistic costs but weakened or turned negative under moderate/stress assumptions and/or lacked sufficient trade counts. GBPUSD RSI reversal on H1 had a positive optimistic-cost three-fold result, but it did not survive the complete cross-cost gate. No operational candidate exists.

## 11. Formula, execution, and method corrections
The next isolated revision now includes the following coded research hypotheses and backtest corrections:
- Ichimoku (9,26,52) uses the cloud calculated 26 bars earlier for the current chart location; Chikou confirmation compares the current close with the historical candle range.
- RSI divergence and RSI+MACD divergence confluence only become observable on the bar that confirms the right-hand pivot; no signal is backdated to the pivot.
- RSI(14), ATR(14), ADX(14), +DI/-DI use Wilder smoothing. ADX direction now uses true +DI/-DI rather than a proxy based on recent high/low expansion.
- Stochastic now uses conventional slow Stochastic (14,3,3): raw %K, 3-bar slow %K, then 3-bar %D.
- EMA 9/21 and 5/20 variants remain in the sweep; independent EMA 50/100/200 stack and SMA 150/365 baseline hypotheses were added for SWING and MULTI_DAY.
- Holding-period count now includes the entry bar as the first holding bar. Trades are forcibly closed at the end of their own walk-forward fold and cannot leak into the next fold.
- Stop-loss gaps are filled at the worse bar open rather than at the requested stop price; ambiguous same-bar stop/target still resolves stop-first.

Unit tests cover indicator warmups, Wilder smoothing, DI direction, Stochastic 14,3,3 alignment, confirmed divergence, long baseline signals, exact holding bars, fold-boundary closure, and adverse stop gaps. Full research CI for the latest backtest corrections is running in [run 50369592694](https://github.com/yahea365/forex-signal-app-/actions/runs/50369592694). Code being present is not evidence of an edge: all added methods remain research-only until the full run, statistical screen, and independent validation pass.

## 12. Data integrity findings
The paired historical CSVs contain 59,352 M15 rows per side and symbol, but raw quality is still REVIEW_REQUIRED:
- EURUSD: 9,266 flat bid bars (15.61%); GBPUSD: 9,269 flat bid bars (15.62%).
- Maximum consecutive flat run: 88 M15 bars; 106 non-15-minute intervals per raw file.
- Matched close-spread median/p95: EURUSD 0.4/7.3 pips; GBPUSD 0.8/14.8 pips.
- 9,262 EURUSD and 9,265 GBPUSD timestamps have both bid and ask flat.
- Weekday decomposition shows 8,968 of 9,262 EURUSD both-flat bars (96.8%) and 8,968 of 9,265 GBPUSD both-flat bars (96.8%) occur on Sundays. Sunday flat rates are 89.0% for both pairs; the observed Sunday flat counts are exactly 420 per UTC hour from 00:00 through 20:59, plus 148 at 21:00 UTC. This is consistent with the FX weekly closure and reopening pattern.
- Remaining weekday both-flat counts are 294 EURUSD and 297 GBPUSD, concentrated on Wednesday/Thursday (about 1.4% of bars on those days); these likely include scheduled maintenance/rollover periods but need calendar confirmation.
- No malformed OHLC rows, duplicate timestamps, or crossed close spreads were reported by this audit.

The 15.6% flat-bar rate is therefore not evidence of a general provider failure: nearly all paired flats follow the Sunday closure pattern. The research pipeline still keeps explicit retain-flat versus exclude-flat sensitivity, while the operational-quality review should distinguish expected closed-market intervals from unexplained weekday flats.

## 12. Decision
Current status: **NO-GO for strategy approval**. The workflow and research code can run, but current evidence does not establish a robust, cost-aware edge in any of the four families. Continue with the flat-bar treatment comparison, then statistical uncertainty and multiple-testing controls, then obtain better source data and repeat family-specific research. No method is promoted to the operational architecture.
