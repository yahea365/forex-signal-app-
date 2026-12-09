# ELIA QUANT — independent research branch

This branch is an isolated development line based on the ELIA TRADE codebase.
The `main` branch is not modified. The first milestone adds a separate
research-only probabilistic forecast module under `app/quant_lab/`.

## Current milestone: v0.1.0
- Keeps the existing eight-core ELIA implementation intact as the baseline.
- Adds an independent M15 research forecast for EURUSD and GBPUSD.
- Adds a constrained GARCH(1,1)-style volatility recursion, a transparent
  TREND/RANGE/STRESS regime classifier, and deterministic block-bootstrap
  distributions for 30m, 4h and 24h horizons.
- Requires at least 160 uninterrupted M15 candles and rejects stale timestamps.
- Marks all output UNCALIBRATED / RESEARCH_ONLY. It must not be interpreted as
  a win probability or a trade instruction.
- No broker connection, credentials, order placement or auto-trading.

## Separation rule
The new engine is not wired into the production API or the original eight-core
pipeline yet. Integration is a later milestone after isolated tests, interface
review, and forward-paper evaluation. This prevents experimental forecasts
from silently changing ELIA TRADE signals.

## Next milestones
1. Add unit tests for data gaps, stale bars, malformed OHLC and deterministic output.
2. Build an independent forward-forecast ledger and calibration report.
3. Add optional trained ML models only after walk-forward evidence supports them.
4. Integrate the quant branch into a separate app/service and compare both systems
   on identical market snapshots.
5. Produce Android package only after the independent app passes build and device checks.

## Eight-core research upgrade — v0.2 development

The isolated Quant service now exposes `POST /api/quant/eight-core`, which
runs the copied eight-core analysis stack against the same snapshot contract:
four technical setup engines (SCALP, SWING, MULTI_DAY, REVERSAL), two research
forecast engines, DXY context, and economic-news context.

The eight-core report now includes a shadow quality overlay:
- Cross-engine technical direction conflict detection.
- 24-hour agreement/disagreement between the statistical and predictive-AI
  research engines, only when both provide directional outputs.
- Pair-aware DXY alignment diagnostics (a stronger DXY normally maps to
  downward pressure on EURUSD/GBPUSD, and vice versa).
- Permutation entropy and a nearest-neighbour divergence-slope proxy as
  exploratory nonlinear predictability diagnostics.

Important safety boundary: these overlays do not vote, create a signal, change
entry/SL/TP, or block a technical setup. The divergence value is explicitly a
finite-sample proxy, not a validated largest Lyapunov exponent. Thresholds
must be tested in chronological walk-forward and live paper evaluation before
any gating role is considered.

The original ELIA TRADE `main` branch remains untouched. This is still not an
APK and no live service deployment or real-market validation is claimed.

## Strategy and event-policy changes in the Quant copy

- SWING now requires an H1 pullback into the EMA20 area and a separate closed
  candle reclaim/rejection in the H4 trend direction. A late breakout alone is
  not an entry trigger. SELL is withheld below RSI 30 and BUY above RSI 70;
  ATR-based SL/TP includes a spread-cost floor.
- High-impact news no longer creates a pre-release blackout in this branch.
  Before release it is watch-only. In the first 15 minutes after release, the
  Quant adapter waits for actual-vs-forecast data, explicit currency impact
  semantics, and a measured closed M5 reaction aligned with the pair bias.
  Missing or conflicting post-release evidence keeps the result at WAIT.
- Calendar coverage, timestamps, DXY freshness, quote quality and candle
  integrity remain fail-closed. A missing/invalid data source is not treated
  as a neutral market condition.

The optional CNN-BiLSTM and XGBoost architectures, chronological training utilities,
purged splits, walk-forward evaluation, artifact loading and research-only
inference endpoint have since been added. Model weights are not part of the
runtime until a training artifact has completed, been reviewed and explicitly
configured. Live 2Y yield feeds and a validated largest-Lyapunov estimator remain
unimplemented. No accuracy or return claims are made.


## ELIA QUANT Android dashboard and package

- A dedicated Persian dashboard now lives in `app/quant_lab/mobile/` and is served by the independent Quant API at `/`.
- Dashboard areas include eight-core analysis, probabilistic horizons/regime summaries, trained-model inference, model readiness diagnostics, and forward-ledger metrics.
- A snapshot JSON can be imported and passed to the Quant endpoints. The API does not yet run its own self-contained live market-data collector; live use needs a trusted timestamped snapshot source.
- `.github/workflows/elia-quant-android.yml` builds an audited Android package with application ID `app.elia.quant.debug`.
- The offline APK is an installable preview only. It deliberately has no Internet permission and cannot fetch live prices, submit snapshots, or query model artifacts.
- An online APK is produced only when the repository secret `ELIA_QUANT_ANDROID_API_BASE_URL` contains the real HTTPS origin of a deployed Quant API. No placeholder host is accepted.
- The current service Blueprint is prepared in `render.quant.yaml`, but a Quant web service is not yet confirmed as deployed. The persistent forward ledger also needs a durable storage path before long-term hosted use.
