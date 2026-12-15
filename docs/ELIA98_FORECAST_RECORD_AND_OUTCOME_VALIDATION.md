# ELIA98 Forecast Record and Outcome Validation

Date: 2026-12-15
Scope: isolated research module only; no ELIA QUANT core mutation, production release, or trade execution.

## 1. Forecast-record admission checks

Before a forecast is persisted, the ledger now checks:

- Symbol/horizon/timeframe are the registered first slice: EURUSD / SCALP / M5.
- Data receipt and forecast issue times are ordered; the cutoff cannot be after receipt.
- Historical OHLC rows are finite, positive, geometrically valid, and strictly contiguous at the registered M5 interval.
- The cutoff equals the close boundary of the final historical bar; the model's forecast origin must equal that cutoff.
- The input window contains no explicitly unclosed bars.
- Model identifier, horizon, calibration state, execution-disabled flag, simulation count, and deterministic seed fingerprint meet the contract.
- Future-high and future-low price/time quantiles are present, finite, monotonic, within the horizon, and event timestamps agree with the time quantiles.
- A probability claim is rejected; bootstrap frequencies remain simulation frequencies, not calibrated event probabilities.
- Data, model source, configuration, seed and complete forecast payload are fingerprinted before append-only persistence.

## 2. Outcome admission checks

The outcome label policy is FUTURE_PATH_EXTREMA_V1. It records the realized maximum HIGH and minimum LOW inside the registered fixed future-bar window. It does not label a confirmed reversal or tradable pivot.

The labeler requires exactly the registered number of future bars, beginning at the forecast origin, with contiguous timestamps, valid OHLC geometry, and a fully closed observation window. The outcome retains the source future OHLC bars and their SHA-256 digest.

Before saving an outcome, the ledger reruns the labeler from those retained source bars and compares the complete recomputed label with the submitted outcome. A modified high/low price, event time, bar index, source series, or policy metadata is rejected. Forecast and outcome rows remain separate, immutable records; duplicate identical outcomes are idempotent and conflicting outcomes are rejected.

## 3. Forecast-versus-realized evaluation

After an outcome has been admitted, the ledger read view exposes:

- Signed and absolute median price error for future high and future low.
- Absolute price error in EURUSD pips.
- Pinball loss at q05, q25, q50, q75 and q95, plus the mean across those five quantiles.
- Whether the realized value fell inside the forecast q05–q95 interval.
- Absolute timing error in M5 bars between realized extremum time and predicted median time.

These are descriptive per-forecast diagnostics. One record cannot establish calibration, coverage reliability, predictive skill, or economic value. Aggregate evaluation still requires a pre-registered sample, walk-forward/out-of-sample testing, suitable baselines, dependence-aware uncertainty estimates, and transaction-cost analysis.

## 4. Read-only validation endpoint and page

- POST /api/elia98/forecasts/{forecast_id}/validate reads only the ELIA QUANT shared cache, selects the registered future bars, and appends the outcome only after the full horizon is observable.
- GET /api/elia98/forecasts joins each forecast with its outcome and computed per-record errors. A forecast without a closed future window remains AWAITING_FUTURE_WINDOW.
- The ELIA98 page offers a validation action for records that do not yet have an outcome and displays realized extrema and price/time errors after successful validation.

## 5. Evidence boundary

Unit tests use deterministic fixtures to verify software contracts only. They are not real-market observations and do not constitute a forecast experiment. No live EURUSD forecast or realized outcome is claimed by this document. The research model remains RESEARCH_BASELINE_NOT_VALIDATED; calibration, OOS skill, reversal identification and economic acceptance remain open. No execution path is enabled.
