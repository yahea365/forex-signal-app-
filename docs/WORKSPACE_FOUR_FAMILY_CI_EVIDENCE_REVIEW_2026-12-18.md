# Workspace Four-Family Research — CI and Evidence Review (2026-12-18)

## Scope and safety
- Branch: `research/workspace-four-family-lab-20261218`
- Workflow run: [50364925141](https://github.com/yahea365/forex-signal-app-/actions/runs/50364925141)
- Run conclusion: **success**. Compile, unit tests, raw-history QA, baseline experiment, indicator/price-action sweep, robustness gate, focused SCALP runner, and artifact upload all completed successfully.
- Research-only. `execution_enabled=false`; no live signal, execution, broker, ELIA QUANT production core, or Railway change is authorized by this work.
- No untouched holdout was used. A successful CI run validates code and workflow, not trading performance.

## Results from uploaded workflow artifact
Artifact: `WORKSPACE_FOUR_FAMILY_INDICATOR_SWEEP` (5 JSON reports).

| Stage | Reported scope | Result |
|---|---:|---|
| Baseline four-family report | 216 rows; 54 per family | No row showed all-fold-positive status in report output |
| Indicator/price-action sweep | 360 cost-run rows, 120 symbol/family/strategy/parameter groups, 3 cost sensitivities × 3 chronological folds | 5 preliminary positive-all-fold rows were reported, but this is not cross-cost robustness |
| Conservative robustness gate | 120 groups; 9 fold checks across 3 cost cases | **0 robust candidates**; all 120 classified `NO_GO_NOT_ROBUST` |
| Focused SCALP runner | 126 rows across EURUSD and GBPUSD; M15 proxy only | **0** with positive expectancy in all 3 folds for a given run |

The most promising isolated results remain unstable across chronological folds and/or cost assumptions. No strategy is approved, promoted, or described as validated.

## Data quality and coverage
- Only paired EURUSD and GBPUSD M15 history is present in the repository; no verified USDJPY data.
- No genuine M1/M5 scalp sample; SCALP result is an M15 proxy and cannot establish tick/M1 scalp behavior.
- Higher timeframes are resampled from M15; H1 tests are not independent native H1 provider data.
- Source interval in audit begins 2024-12-01 and ends 2026-12-04 (UTC timestamp bounds); there are 106 M15 gaps per symbol.
- Flat-bar share is about 15.6% in the raw paired series. Some rows were excluded by the backtest path (EURUSD 9,269; GBPUSD count to be checked in raw artifact); provider provenance/session cause is unresolved. This creates a material risk of selection bias and must be investigated before trusting results.
- Median close spread: EURUSD ~0.40 pip, GBPUSD ~0.50 pip; p95 close spread ~7.3 pip and ~8.0 pip respectively. These historical observed spreads are not proof of broker fills.
- Commission, slippage, swap, latency and broker execution remain sensitivity assumptions or unverified—not calibrated from the user's broker.

## Interpretation
1. The pipeline is now executing end-to-end on CI, with schema handling fixed.
2. Current backtests do **not** show robust positive expectancy for any of the four families under the stated gate.
3. A high isolated win rate or positive single-fold expectancy is insufficient; net expectancy across time and costs is the selection criterion.
4. The 15.6% flat-bar rate, gap handling and exclusions may distort outcomes. Resolve raw-data provenance and rerun with transparent alternative treatments (keep flagged bars, exclude only documented bad records, and compare results).
5. No claims of >80% win rate, guaranteed profitability, or production readiness are supported.

## Step-by-step next research sequence
1. **Data provenance / flat-bar audit:** classify each flat bar by session, repeated quote vs bad record, source timestamp and adjacent bid/ask state; report retained/excluded counts per symbol and test both retain-flagged and strict-clean variants.
2. **Data integrity regression tests:** assert monotonic UTC timestamps, duplicate handling, complete M15 interval rules, bid/ask alignment, spread nonnegative, flat-streak reporting, and explicit excluded-row accounting.
3. **Baseline reconciliation:** ensure the same trade simulation contract is used across baseline, sweep and family runner (signal close, next-bar execution, bid/ask side, SL/TP same-bar stop-first, no look-ahead).
4. **Cost calibration:** replace assumptions with a documented broker-specific commission/swap/slippage model only when real broker evidence is available; until then keep sensitivity labels.
5. **Family-by-family hypotheses:** run one family at a time; compare trend, breakout, mean reversion and reversal hypotheses with pre-registered parameter ranges; keep all failed variants.
6. **Statistical validation:** add trade-level uncertainty intervals, block/bootstrap robustness, multiple-testing correction, regime/session breakdown and a final untouched chronological holdout.
7. **Data expansion:** acquire verified M1/M5 for SCALP, H4/D1 native or complete-source coverage for swing/multi-day, and paired USDJPY bid/ask with verified pip convention; align DXY/news/rates only when provenance and timestamps are available.
8. **Acceptance decision:** no candidate enters an operational architecture unless net expectancy survives all folds/costs, sufficient trade count, uncertainty and untouched holdout, and receives explicit scientific approval.

## Status
- CI/workflow: PASS
- Unit tests and compile: PASS (workflow steps succeeded)
- Research robustness gate: FAIL for all candidates (expected screening result)
- Strategy validation / untouched holdout / broker realism: NOT DONE
- Live/production integration: NOT DONE and prohibited in this branch
