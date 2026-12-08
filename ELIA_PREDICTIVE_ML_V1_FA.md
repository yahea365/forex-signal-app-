# ELIA Predictive ML V1 — research specification

Status: isolated experiment branch; not connected to production or Android.
Execution: disabled; this module never sends orders.
Probability status: raw classifier scores are not calibrated win probabilities.

## Goal
Test whether a compact supervised model adds repeatable predictive value over a no-change baseline for EUR/USD and GBP/USD, using only information available at each M15 candle close.

## Models compared
- Logistic Regression with training-only standardization.
- Histogram Gradient Boosting with regularization.
- No-change/WAIT baseline.

The simpler model is not presumed inferior. A complex model is retained only if it demonstrates robust out-of-sample improvement.

## Inputs
A deliberately compact 15-feature set:
- 1/4/8/16-bar returns;
- 8/32-bar realized volatility;
- 8/32-bar ATR-normalized drift;
- 16-bar path efficiency;
- current range/ATR, candle body/range and close location;
- observed close spread in pips;
- UTC hour sine/cosine.

All features use the current and prior CLOSED M15 candles only. Samples crossing missing or non-15-minute timestamps are excluded.

## Targets and costs
Three classes: SELL, WAIT, BUY. Labels are derived from executable bid/ask closes at the future horizon:
- BUY: future bid close minus current ask close;
- SELL: current bid close minus future ask close;
- WAIT: neither side clears the minimum net edge.
The label includes the observed spread and an additional 0.10 pip round-trip cost assumption. It does not yet include broker commission, swap, or separately measured slippage.

Horizons:
- 30 minutes (2 M15 bars)
- 4 hours (16 M15 bars)
- 24 hours (96 M15 bars)

## Validation
- Expanding chronological walk-forward folds.
- Horizon-sized purge before each test block to reduce overlapping-label leakage.
- Preprocessing for Logistic Regression is fitted within each training fold only.
- Metrics: accuracy, balanced accuracy, macro-F1, multiclass Brier score, trade count, win rate, net pips, profit factor and max drawdown.
- A probability threshold is used only as an experimental trade filter. The score is not a calibrated probability.
- Non-overlapping paper positions are enforced per horizon.

## Acceptance gates before any integration
1. The model must beat the no-change baseline on more than one test period and both pairs, not just one favorable regime.
2. Positive net expectancy after realistic broker costs, with adequate sample size.
3. Calibration must be evaluated and corrected on a separate chronological calibration set before showing probability percentages.
4. Results must remain stable under alternative costs, thresholds, and market regimes.
5. Forward-paper monitoring must confirm the out-of-sample findings.
6. Only after independent review may a separate integration PR be considered.

## Known limitations
- The current experiment uses historical Dukascopy M15 bid/ask OHLC files already stored in the repository.
- No order-book or true consolidated order-flow data is used.
- Economic-news and DXY features are deliberately excluded from V1 to isolate the price-only model.
- The additional 0.10 pip cost is an assumption, not a verified broker-specific slippage estimate.
- This is research, not a trading recommendation or production signal engine.
