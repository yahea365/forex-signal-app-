# ELIA QUANT — OBSERVER feedback layer

OBSERVER closes the measurement loop without adding a ninth trading engine or enabling execution.

## Flow
Eight-core candidates -> existing Meta-Controller -> OBSERVER candidate ledger -> read-only quote outcome tracker -> per-engine Platt calibrator -> historical feedback annotations returned to Meta-Controller.

## What is persisted
- Every directional Meta-Controller candidate, including ACCEPTED, REVIEW, WATCHLIST and REJECTED decisions.
- The decision reasons, engine/cycle, symbol, direction, entry, stop, targets, uncertainty, regime, beta and score when available.
- Counterfactual TP/SL/TIMEOUT outcome, favorable/adverse excursion and elapsed time.
- Historical outcomes grouped by decision and engine.

## Counterfactual methodology
- BUY is marked with executable exit-side Bid; SELL with Ask.
- When a polling interval skips over both stop and target and their intraperiod order cannot be known, stop-loss is conservatively recorded first.
- Outcomes are observational counterfactuals from sampled quotes, not exchange fills or proof of attainable execution. Spread is represented by using the close-side quote; slippage and commission are not assumed away as known facts.
- Candidate expiry is retained; timeout is reported separately from TP-first and SL-first.

## Calibration
- Platt calibration is fit separately for each engine, only after at least 100 resolved TP1/TP2/TP3-or-SL outcomes; the earliest 80% train and the latest 20% form a chronological holdout, and both classes must appear in both parts.
- TIMEOUT observations are excluded from binary calibration.
- Calibrated p(win) and holdout Brier score are shown as research diagnostics only. Veto effectiveness is grouped by reason code to reveal when rejected candidates would have reached TP or SL.
- No Kelly sizing, lot sizing, automatic threshold changes, broker access or trade execution is enabled. Historical veto outcomes are fed back as annotations so policy changes can be evidence-based and reviewed rather than silently self-modifying.

## API
- `GET /api/quant/observer/report` — summary, decision outcome groups, engine breakdown, calibrator status and latest candidates.
