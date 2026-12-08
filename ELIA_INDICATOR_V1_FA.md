# ELIA Indicator V1 — Research implementation

## Scope
This is an isolated research module on branch `research-v3-liquidity-forecast`; it is not wired to the production API or Android app and does not place trades.

## Design
- Three independent horizons: scalp (M15 preferred, M5 fallback), swing (H1), multi-day (H4/D1 consensus).
- Per-horizon diagnostics combine regime/path, pre-move activity, sweep/reclaim and later structure-break trigger.
- A raw sweep is never an entry. Confirmed Sweep→Break→Trigger is required for directional BUY/SELL or reversal.
- Early watch is a setup-forming alert only; neutral direction cannot become a BUY/SELL.
- Scalp is not vetoed by H4/D1; this preserves counter-trend short-horizon opportunities.
- Spread/ATR cost gate can block a horizon.
- Scores are heuristic evidence scores, not calibrated probabilities.

## Research interpretation
Recent literature supports separating move occurrence/volatility from direction, using interpretable models and optimizing net utility after costs rather than raw accuracy. It also warns that apparent FX edges can disappear after costs and robust out-of-sample correction. The 2026 SSRN null-result study is a preprint and is treated as a caution, not definitive proof. The liquidity-sweep evidence found in retail-accessible sources is also largely preprint-level; therefore sweep is used as a conditional structure feature, never as assumed institutional order-flow truth.

## Required validation before any live integration
1. Run all unit tests and static checks in the complete repository.
2. Build an outcome-labeling harness for 5m/15m/1h/4h/1d/2d/5d first-passage outcomes.
3. Evaluate EURUSD and GBPUSD separately with bid/ask, spread, slippage and commission.
4. Use purged/embargo walk-forward splits; fit thresholds only on training windows.
5. Report net expectancy, drawdown, turnover, profit factor, calibration and confidence intervals, plus BUY/SELL and session/regime breakdowns.
6. Compare against simple baselines and the frozen production engine; run forward-paper before considering a merge.

## Research sources
- López-Herrera et al. (2025), FX directional forecasting with time-series CV and dynamic costs: https://link.springer.com/article/10.1007/s44163-025-00424-4
- Jukl & Lansky (2026), feature-selection bias and short-horizon FX trading: https://www.mdpi.com/3042-5042/3/1/6
- Larkin & Larkin (2026), move-occurrence vs direction on EURUSD tick data (SSRN preprint): https://papers.ssrn.com/sol3/Delivery.cfm/6919443.pdf?abstractid=6919443&mirid=1
- Gaona et al. (2026), intraday strategy selection under transaction costs: https://www.frontiersin.org/journals/applied-mathematics-and-statistics/articles/10.3389/fams.2026.1888767/full
- Witkowski (2026), switching-cost regularization: https://link.springer.com/article/10.1007/s10614-026-11437-1
- Szafranek & Rubaszek (2025), intraday FX volatility connectedness and uncertainty: https://www.sciencedirect.com/science/article/pii/S0261560625001330
- Costa (2026), liquidity-capture/breakout study (SSRN preprint; unverified claims): https://papers.ssrn.com/sol3/Delivery.cfm?abstractid=6592020

## Current status
The module and tests are committed as research artifacts only. No profitability claim is made. Full repository tests and market-data walk-forward validation remain outstanding.
