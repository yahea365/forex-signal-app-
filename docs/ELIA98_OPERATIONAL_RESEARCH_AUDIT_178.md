# ELIA98 Operational Research Audit — AUDIT-178

Date: 2026-12-15
Branch: `feature/elia98-isolated-module-20261213`
Scope: source-of-truth engine identity reconciliation, turning-point forecast capability audit, and CI evidence reconciliation.
Release boundary: isolated research branch only. No merge to ELIA QUANT release branch, no production deployment, and no production execution changes.

## 1. Purpose

This audit corrects ambiguity between two separate eight-item code registries. It does not assign historical identities to either registry and does not claim scientific acceptance.

## 2. Two distinct eight-item registries found in source

### 2.1 Research diagnostic registry

Source: `app/quant_lab/elia98/research_engines.py`

The implemented research-diagnostic identifiers and code names are:

| ID | Code name | Display name |
|---|---|---|
| E1 | PRICE_DYNAMICS | Price Dynamics |
| E2 | WAVE_STRUCTURE | Wave Structure |
| E3 | WAVELET_SIGNAL | Wavelet & Signal Processing |
| E4 | TURNING_POINT | Turning-Point Intelligence |
| E5 | REGIME_CYCLES | Market Regime & Cycles |
| E6 | STATISTICAL_FORECAST | Statistical Forecasting |
| E7 | CROSS_MARKET_CONTEXT | Cross-Market & Causal Context |
| E8 | UNCERTAINTY_VALIDATION | Uncertainty & Validation |

These are research diagnostics. Their code declares `IMPLEMENTED_RESEARCH_DIAGNOSTIC`, `scientific_status=NOT_VALIDATED`, `historical_method_mapping=NONE_CLAIMED`, `read_only=true`, and `execution_enabled=false`.

### 2.2 Strategy prototype registry

Source: `app/quant_lab/elia98/strategies.py`

A separate eight-item registry exists:

| ID | Prototype name |
|---|---|
| ENGINE-01 | Trend & Market Structure |
| ENGINE-02 | Momentum & Oscillator |
| ENGINE-03 | Mean Reversion |
| ENGINE-04 | Breakout & Retest |
| ENGINE-05 | Volatility & Range |
| ENGINE-06 | Multi-Timeframe Alignment |
| ENGINE-07 | Statistical Distribution |
| ENGINE-08 | Ensemble Forecast |

The source explicitly identifies these as new strategy prototypes, not recovered METHOD-001..070 identities. They are not connected to the ELIA98 status/decision API and are not approved operational engines.

### 2.3 Historical engine identity

The canonical `engine_contracts.py` intentionally keeps `ENGINE-01..ENGINE-08` identity and METHOD mapping unresolved, disabled, and WAIT-only. Neither registry above is evidence of the original historical eight-engine naming. Do not merge, rename, or reinterpret these registries as the historical architecture.

## 3. Turning-point and future-extrema capability audit

Sources:
- `app/quant_lab/elia98/research_engines.py`
- `app/quant_lab/elia98/turning_point_forecast.py`
- `tests/test_elia98_turning_point_forecast.py`

Verified code behavior:

1. E4 computes heuristic top/bottom risk scores and structural reference zones from completed historical bars. These zones are explicitly not predicted turning prices; time-to-turn and probability are null.
2. E4 also calls `bootstrap_path_extrema`, which simulates future OHLC paths and estimates quantiles for the maximum future HIGH and minimum future LOW over a fixed bar horizon, including estimated time-index/time quantiles.
3. The Bootstrap routine is explicitly a research baseline, not a calibrated turning-point probability model. It does not establish a confirmed reversal, tradable pivot, or probability claim.
4. E6 produces a Gaussian independent-increment statistical baseline and multi-step price-path quantiles. Its own output says NOT_CALIBRATED and NOT_A_TURNING_POINT_DISTRIBUTION.
5. The current unit tests use deterministic synthetic fixtures for software behavior. They are not empirical market-data experiments and cannot be cited as predictive validation.

Consequently, a numeric future-extrema baseline exists in code, but validated early prediction of true reversal highs/lows and their timing has not been demonstrated.

## 4. Data readiness contract

Source: `app/quant_lab/elia98/router.py`

The shared ELIA QUANT adapter is read-only and does not fetch a parallel provider feed. Its current `data_valid` gate requires fresh quotes for both EURUSD and GBPUSD and at least 60 bars for each pair on M5, M15, H1, H4, and D1. DXY/news are contextual inputs and may be absent; missing aligned DXY history is reported as unavailable rather than fabricated.

This gate is a software readiness condition, not proof that the data has complete historical availability timestamps, immutable raw tick coverage, or sufficient OOS sample size.

## 5. Verified CI evidence for PR #106 head

Commit under test: `3a996ccc1559bf46536bc6342329c270d30d658d`

Workflow run: `49568025064` — ELIA 98 isolated module CI
- Result: SUCCESS.
- Compile modules: passed.
- JavaScript isolation checks: passed.
- Isolation and operational label contract tests: passed.
- ELIA QUANT container build: passed.

Workflow run: `49568028049` — ELIA QUANT 1.4.2 ELIA98 online APK gate
- Live staging endpoint checks: passed (HTTP 200 for /health, /elia98, /api/elia98/status, /api/elia98/research-manifest).
- Online APK Gradle build: passed.
- APK package/permission/signature/checksum audit: passed.
- Android 14 emulator installation: NOT COMPLETED; emulator never booted and ADB repeatedly reported device `emulator-5554` not found, ending with `Timeout waiting for emulator to boot`.
- Artifact publication: skipped because the emulator step failed.

Interpretation: this failure is at the Android emulator boot/infrastructure stage, not at Python compilation, app compilation, live staging gate, APK assembly, or APK package audit. It does not prove that the APK installs successfully on a device. No installable artifact was published by this run.

## 6. Next implementation slice — pre-registered empirical forecast

The first empirical slice must be built around the existing Bootstrap baseline, not a newly invented engine identity.

Required tasks:

1. Freeze one real, immutable, point-in-time market dataset and record source, timestamps, availability times, checksum, and data-vintage IDs.
2. Select one symbol and one horizon for the first run; EURUSD/SCALP is the proposed first slice, subject to verified data availability.
3. Freeze the forecast origin and strictly completed input bars.
4. Generate the future-high and future-low price/time distributions before the evaluation window begins.
5. Register all forecasts immutably, including model/code/config hashes and the exact simulation seed.
6. Generate labels only after the future window closes, with a pre-registered pivot/event definition and confirmation time.
7. Compare with Persistence, Historical Distribution, and a simple statistical baseline.
8. Run chronological walk-forward with purge/embargo based on overlapping target intervals.
9. Report price error, time error, interval coverage, event precision/recall, lead time, calibration, and baseline skill separately.
10. Keep the model RESEARCH_ONLY unless all five scientific gates are independently passed.

Do not use synthetic test fixtures as market data. Do not select horizon lengths, pivot windows, thresholds, or bootstrap settings after inspecting the final test outcomes.

## 7. Current status

| Item | Status |
|---|---|
| E1..E8 research diagnostics | Implemented diagnostic code; not scientifically validated |
| ENGINE-01..08 strategy prototypes | Prototype code; disconnected from approved decision path |
| Historical eight-engine identity | Unresolved |
| METHOD-008..012 | Unresolved; titles must not be guessed |
| Future path extrema Bootstrap | Implemented research baseline; not calibrated |
| True turning-point prediction | Not validated |
| Live shared data adapter | Read-only code path; strict readiness gate |
| Empirical real-market forecast experiment | Not yet run |
| OOS skill / calibration / economic value | Not established |
| Five acceptance gates | NOT ASSESSED / NOT ACCEPTED |
| ELIA QUANT core and production | Unchanged |

## 8. Release and safety decision

Continue only on the isolated ELIA98 research branch. Keep all forecast outputs non-executable. Do not merge, deploy to Railway production, publish an APK as install-verified, or enable any trading path based on this audit.


## 9. Implementation increment — immutable forecast ledger (2026-12-15)

The following isolated research code has now been added on this branch:

- `app/quant_lab/elia98/forecast_ledger.py`
  - Append-only SQLite forecast table under the existing application database path (`FX_APP_DB_PATH`), with a module-specific table namespace.
  - Canonical SHA-256 hashes for frozen inputs and forecast records.
  - SQLite triggers reject update/delete attempts against forecast rows and outcome rows.
  - Outcomes are stored separately and require the registered future horizon to have closed.
  - Identical frozen forecast payloads are idempotent; a second conflicting outcome is rejected.
- `POST /api/elia98/forecasts/first-slice`
  - Uses only the current ELIA QUANT shared read-only cache.
  - Fixed pre-registered slice: EURUSD, M5, SCALP, 12 bars, 512 Bootstrap simulations.
  - Fails closed if the shared snapshot, closed-bar history, or receipt-time check is unavailable.
  - No client-supplied prices, external feed, order, signal, or production-core mutation.
- `GET /api/elia98/forecasts`
  - Reads frozen forecast records and ledger counts; it does not generate forecasts.
- Added tests:
  - `tests/test_elia98_forecast_ledger.py`
  - `tests/test_elia98_forecast_api.py`

### Important boundary

The new code makes forecast registration and provenance operational as software, but it does not mean a real-market forecast has already been produced. That requires the live shared cache to pass the runtime gates and an explicit POST request. It also does not yet implement the final pivot-event labeler or walk-forward evaluator. No outcome endpoint is exposed until the event-label policy is pre-registered and reviewed.

### Verification status for this increment

The latest PR head at the time of this update is expected to run the isolated CI workflow. Until that run finishes against the exact head SHA, the new ledger/API tests remain pending. The APK workflow is not a scientific validation step and Android installation remains unverified.
