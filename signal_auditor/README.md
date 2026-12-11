# ELIA SIGNAL AUDITOR

Independent, read-only evaluation package for ELIA QUANT.

## Safety boundary
- Does not modify the ELIA QUANT runtime, production database, Railway service, or broker settings.
- Runs on a dedicated GitHub Actions runner and publishes reports as workflow artifacts.
- No orders are placed or sent to a broker.

## What is actually evaluated
The current eight-core specification contains four technical setup engines, two research forecast engines, and two context engines. It is not eight independent signal-generating strategies.

This first audit version replays the three technical setup functions that can be evaluated from the committed M15 BID/ASK history:
- SWING
- MULTI_DAY
- REVERSAL

SCALP is explicitly marked not evaluable because no M5 history is committed. The separate ML scalp path also requires a validated probability stream. Forecast calibration, DXY, and news are recorded as separate evidence gaps rather than being misrepresented as trade motors.

## Method
- Match BID and ASK candles by exact timestamp.
- Validate OHLC and spread ordering.
- Aggregate complete M15 candles into closed H1/H4/D1 bars only.
- Generate each candidate from data available at the signal candle close.
- Fill at the next M15 open on the executable side: ASK for BUY, BID for SELL.
- Exit on executable BID for BUY and ASK for SELL.
- Resolve same-bar stop/target collisions as stop-first.
- Use six chronological walk-forward folds. The last two folds form the final 20% holdout.
- Show additional round-turn cost sensitivity at 0.0, 0.2, 0.5 and 1.0 pips. These are assumptions, not verified broker charges.
- Exclude swap because broker-specific financing data is not available.

## Run locally
From the repository root:

    python tools/elia_signal_auditor.py --output-dir reports

The workflow artifact contains a Markdown report and a JSON report. A result is not a pass based on win rate alone; expectancy, profit factor, drawdown, sample size, and stability across folds must be considered together.


## Engine provenance
The replay imports a frozen copy of app/elia_ai_engine_v3.py from the active ELIA QUANT deployment source branch at commit fcef4455d9032816a221fc28424ff7877c30342a (blob 0b70667676f5bc8b4bce43cdc791e5477a01c8cc). The auditor does not import the potentially older default-branch engine file.


## Phase 1 boundary
The M15 input window is capped at 300 bars per decision to match the production snapshot contract. The Q-MOE candidate layer and separate ML scalp module are not yet replayed in this first stage; their expert coverage requires additional volume and historical macro/event inputs. They remain explicit follow-up audit targets.
