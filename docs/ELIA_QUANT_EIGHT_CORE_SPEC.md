# ELIA QUANT — Eight-Core Research Specification

This specification consolidates the multi-cycle FX research plan and the five follow-up additions. ELIA QUANT is an isolated signal/research branch. The production `main` / ELIA TRADE branch is not modified. No module places broker orders.

## Eight operational cores

1. SCALP technical setup: M5/M15 execution context; short-horizon pullback/mean-reversion research.
2. SWING technical setup: H1/H4 trend and confirmed pullback.
3. MULTI_DAY technical setup: H4/D1 alignment and multi-session pullback.
4. REVERSAL technical setup: exhaustion/reversal conditions with independent risk checks.
5. Probabilistic forecast: bootstrap distribution and volatility/regime diagnostics.
6. Predictive AI: independently trained research classifier with abstention.
7. DXY macro context: timestamp/source validated dollar context.
8. Economic calendar context: source/coverage validation, pre-release watch only, and post-release actual-vs-forecast plus closed-M5 reaction verification.

The eight-core orchestrator keeps the four technical setup engines distinct from research forecasts and macro/event context. Research overlays do not create or vote on trade signals.

## Additional predictive-model layer

- CNN-LSTM / CNN-BiLSTM sequence architecture is defined in `app/quant_lab/predictive_models.py`.
- Three independent feature profiles are provided: SCALP (M5), SWING (H1), MULTI_DAY (D1).
- Rolling supervised sequence construction creates DOWN/FLAT/UP labels using only future bars for labels; chronological splits prevent random shuffling.
- CNN-BiLSTM training uses ordered train/validation/test partitions and early stopping.
- XGBoost baseline training is optional and uses chronological partitions.
- PyTorch and XGBoost dependencies are optional in `requirements-quant-ml.txt`; they are not installed in the standard signal runtime.

No trained CNN-BiLSTM/XGBoost weights are committed. These models must be trained on verified historical data and evaluated with repeated walk-forward testing before any live inference or ensemble weight is enabled.

## Macro and event features

The feature builder accepts:
- DXY trend context (BUY/SELL/NEUTRAL).
- For EURUSD, sourced US and German 2-year yields.
- For GBPUSD, sourced US and UK 2-year yields.
- Published event surprise only when event semantics and release data are available.

Rate differentials are freshness/source validated. The repository does not yet fetch these yield series from a live provider; the snapshot producer must supply them. No fixed 2.5–5% currency response coefficient is hard-coded.

## Nonlinear diagnostics and price zones

Permutation entropy and the current nonlinear diagnostics remain diagnostic only. The existing Lyapunov-like estimate is not a validated Lyapunov exponent. Repeated OHLC price-zone clustering is an exploratory support/resistance aid, not proof of a dynamical attractor. Neither diagnostic currently blocks or creates a signal.

## Ensemble

The current ensemble blends the existing statistical forecast and predictive-AI forecast with transparent equal research weights. It abstains if either distribution is missing. It is not calibrated and cannot vote on trades. A trained CNN-BiLSTM or XGBoost probability stream may be added only after chronological validation and calibration.

## Forward prediction ledger

SQLite ledger endpoints are exposed by the isolated Quant API:
- `POST /api/quant/ledger/record`
- `POST /api/quant/ledger/{forecast_id}/resolve`
- `GET /api/quant/ledger/metrics`

All ledger endpoints require the `X-Elia-Ledger-Key` header and an `ELIA_QUANT_LEDGER_KEY` environment variable. The record contains symbol, cycle, horizon, reference price, probability distribution, model versions, spread and slippage. Resolution scores the outcome net of recorded spread/slippage and metrics report Brier score and class accuracy. This is an auditable ledger, not an automatic market-data resolver; a trusted caller must submit the realized outcome after the forecast horizon.

For durable deployment, configure `ELIA_QUANT_LEDGER_DB` to a persistent mounted database path. Ephemeral container storage is not durable.

## Validation policy

- Backtests must use bid/ask data, spread, slippage, gaps and stop/target execution rules.
- Use chronological splits, purged labels where horizons overlap, repeated walk-forward windows and a final untouched holdout.
- Report calibration, Brier score, precision/recall by class, expectancy after costs, drawdown and sample size.
- Run at least 1–2 months of paper trading on the same snapshots for ELIA TRADE and ELIA QUANT before any live decision.
- No published paper's accuracy, RMSE or ROI is treated as an expected result for this system.

## Current implementation boundaries

Implemented as research code: eight-core orchestration, two existing forecast engines, ensemble overlay, DXY/news validation, nonlinear diagnostics, yield-differential validator, price-zone heuristic, three-cycle feature engineering, supervised sequence dataset builder, optional CNN-BiLSTM/XGBoost training utilities, and forward ledger/API.

Still not complete: live yield provider, live DXY/news provider reliability audit, trained and versioned CNN-BiLSTM/XGBoost artifacts, repeated walk-forward evaluation, automatic outcome resolver, durable deployed database, paired live snapshot comparison, and deployment/APK packaging.


## Offline training runner (new)

`tools/train_quant_models.py` and `.github/workflows/elia-quant-train.yml` define a reproducible CPU training job over the committed BID history:
- SCALP uses M15 (the available long-span intraday history; no M5 history is present in this repository snapshot).
- SWING uses the available H1 history.
- MULTI_DAY uses the available D1 history.
- The job trains CNN-BiLSTM and XGBoost research candidates, performs repeated purged expanding-window XGBoost evaluation, and stores model files plus a JSON report as a 30-day GitHub Actions artifact.
- Historical macro/news values are intentionally neutralized because timestamp-aligned DXY, 2Y yield and event histories are not bundled. This avoids copying today's context into past training rows.
- The committed history is BID OHLC; therefore these results are directional research diagnostics, not cost-adjusted trading-performance evidence. ASK/spread/slippage must be supplied before any profitability claim.
- CNN checkpoints include their train-only normalization values; XGBoost scaling metadata is stored in the report. The research API exposes `POST /api/quant/models/predict` only when `ELIA_QUANT_MODEL_DIR` points to a reviewed artifact directory. Outputs remain `trade_vote=false` and are not injected into technical signal decisions.
- Training artifacts are not committed, not automatically loaded by the live engine, and do not vote on signals. They must pass review, calibration, and separate forward paper evaluation before any activation.


## Swing-core research addition (shadow-only)

- The swing research module is `app/quant_lab/swing_research.py`.\n- A three-state Gaussian HMM estimates low/normal/high volatility regime probabilities from log absolute H1/H4 returns. It is an unsupervised diagnostic, not a directional trade vote.\n- Triple-barrier labeling enters at the next bar open, uses ATR-scaled profit/stop barriers and a maximum holding horizon, and subtracts an optional round-trip cost. If both barriers are touched in one OHLC candle, the sample is marked AMBIGUOUS and excluded rather than assuming a favorable order.\n- Meta-label dataset construction combines base-signal confidence, direction, momentum, realized volatility, trend efficiency and causal HMM probabilities. Future bars are used only for labels, never for features.\n- The live API attaches HMM regime diagnostics under `symbols.*.swing_research`; no trained meta-label model is loaded. Historical base-signal candidate logs are still required before supervised fitting.\n- This layer is explicitly shadow-only: it cannot block, authorize, reorder or modify baseline signals, and execution remains disabled. No precision improvement is claimed until purged chronological walk-forward testing and cost-aware paper evaluation.\n