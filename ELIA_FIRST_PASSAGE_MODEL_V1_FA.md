# ELIA First-Passage Analogue Model V1 — Research

## What was added
- Three-outcome first-passage model: upper barrier first, lower barrier first, or neither within a fixed horizon.
- Five interpretable state features: 3/12/24-bar ATR-normalized momentum, path efficiency, and relative ATR regime.
- Nearest historical analogue selection with fixed transparent feature scales.
- Strict historical-label purge: each analogue's full outcome horizon must end before the forecast timestamp; default embargo is at least the forecast horizon.
- Ambiguous candles touching both barriers are excluded because OHLC cannot identify intrabar ordering.
- Smoothed empirical frequencies and Wilson 95% intervals are reported alongside raw counts and analogue distances.

## Important limits
This is a research estimator, not a calibrated probability model. It uses OHLC mid-like bars and does not model Bid/Ask execution, spread, commission, slippage, news shocks, or broker-specific feed differences. It emits no entry or execution instruction. The feature scales and nearest-neighbour method are hypotheses requiring validation.

## Required validation before integration
1. Run CI and all existing research tests.
2. Build labels from broker-matched Bid/Ask data for EURUSD and GBPUSD.
3. Purged/embargo walk-forward with strictly chronological folds; fit feature scales and hyperparameters only within training folds.
4. Compare with unconditional base rates, random-walk/no-change, simple momentum, and the frozen V2 engine.
5. Report Brier/log loss, calibration curves/ECE, Wilson intervals, net expectancy after spread/commission/slippage, drawdown, and regime/session breakdown.
6. Run forward-paper and keep the module disconnected from production until it demonstrates stable incremental value.

## Status
Research-only branch. No live integration, no APK change, no profitability claim.
