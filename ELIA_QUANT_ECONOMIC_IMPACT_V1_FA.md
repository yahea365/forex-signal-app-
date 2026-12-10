# ELIA QUANT — Economic Event Impact Research v1

## Scope implemented in 1.3.0 research branch

This module is deliberately shadow-only and does not create, suppress, or modify trade signals.

### Stage 1 — Event study
- Uses timestamped, closed M5 candles (M15 fallback only when M5 is unavailable).
- Measures currency-direction log returns over 15, 60, and 120 minutes after a release.
- Reports sample count, mean basis-point return, sample standard deviation, and a descriptive t-statistic.
- Pair direction is converted into the released currency's direction (base currency versus quote currency).

### Stage 2 — Standardized surprise regression
- Computes Actual minus Consensus/Forecast.
- Standardizes against the historical standard deviation for the same indicator series.
- Estimates a descriptive univariate slope only when at least five valid observations exist.
- Keeps unresolved future releases pending; no actual or consensus values are fabricated.

## Explicit limitations

The current economic calendar is not a historical event database. Many providers do not supply a complete vintage history of Actual, Consensus, Previous, and revised Previous values. Therefore, the current result is an initial diagnostic and may have too few observations for robust conclusions.

The reported t-statistic and regression slope are descriptive only. No causal inference or significance claim is made. Simultaneous releases, liquidity, session, risk regime, rate expectations, and data revisions are not yet controlled.

## Later stages — not represented as completed

1. Event de-overlap, session/liquidity controls, revision surprises, positive/negative asymmetry, and panel regressions.
2. ARIMAX/VAR/SVAR and GARCH-family volatility response, after sufficient aligned history is collected.
3. NLP sentiment/topic features for policy and geopolitical headlines, with source/time provenance.
4. Tree/sequence ML only after walk-forward out-of-sample validation and stable historical event labels.
5. Dashboard showing per-indicator/per-currency effect, sample size, uncertainty, regime stability, and data coverage.

## Safety and governance

- Research output only; no broker credentials or order execution.
- Cannot block, approve, or alter the eight-core signals.
- Missing/ambiguous event values remain unknown.
- Correlation is not described as causation.
- A model is not promoted from research until out-of-sample evidence supports it.
