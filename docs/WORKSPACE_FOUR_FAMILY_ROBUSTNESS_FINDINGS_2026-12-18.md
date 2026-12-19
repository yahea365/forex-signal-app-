# Four-Family Research — Robustness Gate Findings (2026-12-18)

## Status
- Research branch: `research/workspace-four-family-lab-20261218`
- Audited commit: `84386ae1ab4ed5929628bd0bc98fc35874a81c85`
- GitHub Actions run: [50362672965](https://github.com/yahea365/forex-signal-app-/actions/runs/50362672965)
- CI result: **SUCCESS**. The isolated research job completed compile, three unit-test suites, baseline experiments, indicator/price-action sweep, robustness gate, and artifact upload.
- Artifact: `WORKSPACE_FOUR_FAMILY_INDICATOR_SWEEP` (includes baseline, sweep, and robustness-gate JSON reports).
- Live signal engine, ELIA QUANT core, and trade execution remain unchanged; research outputs are not deployable candidates.

## Evidence-based outcome
- Baseline report: 216 result rows across three chronological walk-forward test folds and cost sensitivities.
- Expanded sweep: 360 strategy rows; only 5 had positive expectancy in every fold under the sweep's specific tested condition. This is not sufficient to establish robust edge.
- Robustness gate: 120 candidate groups checked across 3 cost scenarios and 9 fold/cost evaluations per group; **0 robust candidates**.
- Gate required positive expectancy in every tested cost scenario and every walk-forward fold, at least 100 aggregated trades, and at least 5 trades per fold.
- No holdout was used. Passing the preliminary gate would still not establish statistical significance, broker realism, or permission to activate.

## Data and methodology warnings
- Source is M15 paired bid/ask history for EURUSD and GBPUSD; no M1/M5 source, verified USDJPY, aligned DXY, or timestamped news data was available.
- Both symbols show about **15.6% flat bars**, flagged for provider provenance review. These rows were excluded from the backtest after audit; this exclusion requires validation against the source vendor.
- Spread is embedded in bid/ask. Commission, slippage, and swap are sensitivity assumptions, not broker-verified costs.
- Closed-bar signals enter next bar open; same-bar SL/TP is resolved stop-first; walk-forward splits are chronological.
- Grid search is exploratory and vulnerable to multiple-testing and regime drift.

## Decision
**NO-GO / RESEARCH_ONLY for all tested strategies.** Do not promote candidates into operational signal families or live trading based on these results. The goal of a high win rate cannot override negative net expectancy, costs, insufficient data quality, or out-of-sample validation.

## Next scientifically defensible work
1. Trace the flat-bar rate to raw provider files and timestamps; quantify whether it reflects market closures, missing ticks, or data-generation artifacts. Do not silently drop observations without a documented rule.
2. Expand validated source coverage and provenance, ideally real M1/M5 for scalp, and broker-specific bid/ask plus commission, slippage, swap, and execution assumptions.
3. Pre-register strategy hypotheses and a smaller parameter search; add a nested walk-forward or untouched holdout to control multiple testing.
4. Evaluate net expectancy, profit factor, drawdown, trade count, confidence intervals, and fold/cost stability together—not win rate alone.
5. Keep each of the four signal families separately labeled and research-only until independently passing data, statistical, temporal, and economic acceptance gates.
6. Re-run the robustness gate after any data or methodology changes; retain the failed results as audit evidence rather than deleting them.

This report records the measured outcome and limitations; it does not claim that any strategy is profitable, validated, or ready for deployment.
