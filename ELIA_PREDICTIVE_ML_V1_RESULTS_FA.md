# ELIA Predictive ML V1 — first walk-forward results

Run date: 2026-12-08  
Branch: `research/elia-predictive-walkforward-v1`  
Commit tested: `eef208a5f08b72154ad8eccadc0da9c0a14159cb`  
GitHub Actions run: `48070497256` — SUCCESS

## Scope and sample

- EUR/USD and GBP/USD, aligned M15 bid/ask candles from the repository's existing Dukascopy history.
- 59,352 aligned M15 candles per pair.
- 30-minute, 4-hour and 24-hour targets.
- Four expanding chronological walk-forward test blocks per horizon; a horizon-sized purge is applied before each test block.
- 15 compact causal features; no future candles are used in feature construction.
- Models: Logistic Regression and Histogram Gradient Boosting.
- Benchmarks: no-change/WAIT and one-feature 8-bar momentum.
- Labels and simulated returns use executable bid/ask close prices plus an assumed additional 0.10 pip round-trip cost.
- Unit tests: 4 passed; module compilation passed; full historical experiment passed.

## Main results

Net pips below are research-only directional paper results, not broker-account returns. Positions are closed at the forecast horizon, non-overlapping per horizon. The cost assumption does not include verified broker commission, swap, or broker-specific slippage.

| Pair | Horizon | Model | Trades | Win rate | Net pips | Profit factor | Max drawdown |
|---|---|---|---:|---:|---:|---:|---:|
| EUR/USD | 30m | Logistic | 18 | 61.1% | +51.4 | 1.69 | 32.5 |
| EUR/USD | 30m | Hist. Gradient Boosting | 371 | 49.1% | +23.8 | 1.02 | 235.2 |
| EUR/USD | 4h | Logistic | 129 | 55.0% | +95.5 | 1.10 | 210.7 |
| EUR/USD | 4h | Hist. Gradient Boosting | 934 | 50.1% | -42.9 | 0.99 | 438.0 |
| EUR/USD | 24h | Logistic | 141 | 48.9% | -2.3 | 1.00 | 628.8 |
| EUR/USD | 24h | Hist. Gradient Boosting | 167 | 48.5% | -213.5 | 0.92 | 740.4 |
| GBP/USD | 30m | Logistic | 2 | 100.0% | +36.6 | n/a | 0.0 |
| GBP/USD | 30m | Hist. Gradient Boosting | 259 | 45.9% | -599.9 | 0.59 | 606.0 |
| GBP/USD | 4h | Logistic | 93 | 50.5% | -223.7 | 0.80 | 333.2 |
| GBP/USD | 4h | Hist. Gradient Boosting | 737 | 47.4% | -252.6 | 0.96 | 939.9 |
| GBP/USD | 24h | Logistic | 149 | 49.0% | +628.1 | 1.25 | 501.8 |
| GBP/USD | 24h | Hist. Gradient Boosting | 167 | 48.5% | +260.8 | 1.08 | 890.4 |

The one-feature momentum benchmark was negative across all pair/horizon combinations in this run. The no-change/WAIT benchmark produced no trades by design.

## Interpretation

1. The first model has not demonstrated a stable edge across both currency pairs and all horizons.
2. EUR/USD 30m Logistic results are based on only 18 trades; GBP/USD 30m Logistic on only 2 trades. These are far too few to accept.
3. EUR/USD 4h Logistic is mildly positive but has a low profit factor and material drawdown.
4. GBP/USD 24h Logistic is the most promising cell (+628.1 pips, PF 1.25), but its win rate is below 50%, drawdown is 501.8 pips, and the result is not yet confirmed on a later untouched period or forward-paper data.
5. The HistGradientBoosting model is inconsistent and produces large losses in several cells.
6. Balanced accuracy is generally weak (roughly 0.34–0.43); raw model scores are not calibrated probabilities.

## Decision

**Do not integrate V1 into the live signal list and do not replace any of the three existing engines.** The research branch is isolated; no production code, Railway service, Android APK, or trading execution was changed.

## Next research iteration

- Add a chronological calibration segment inside each training window; never calibrate on the final test block.
- Test volatility-scaled move labels and separate "direction" from "meaningful move expected".
- Add only a small number of independently justified context variables (e.g. DXY/relative currency strength and session state) and run ablation tests to prove each adds information.
- Evaluate probability reliability, threshold stability, and performance by market regime.
- Repeat on a later untouched time period and then run forward-paper before considering any production integration.

No accuracy, probability, or profitability claim is made from this first experiment.
