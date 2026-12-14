# SMART TRAILING STOP — ELIA QUANT (staging-only design)

## Scope and safety
- Separate advisory module; no imports into signal-generation engines, candidate selection, signal expiry, or MT4 execution.
- Initial mode: `SUGGEST_ONLY`. The output is a proposal for a human to review; no stop, signal, database record, or broker order is modified.
- Staging/shadow evaluation only. Production and live trading are out of scope.
- A suggestion must never loosen an existing stop. Missing, stale, invalid, or contradictory inputs fail closed.

## Adaptive activation
Use the executable side of the quote (BUY uses bid; SELL uses ask). Define favorable excursion from entry and initial risk (R=|entry-initialStop|). Activate only when favorable excursion is at least (max(0.75\times ATR, 0.75\times R)). ATR and swing levels must be from the signal's own timeframe and a confirmed, closed candle; do not use a forming candle to declare a swing.

## Candidate stop
Combine a volatility trail (1.20 ATR behind executable price) with confirmed market structure (last confirmed swing low minus 0.15 ATR for BUY; swing high plus 0.15 ATR for SELL). Choose the tighter protective level while keeping the stop on the correct side of the executable quote. Require the candidate to protect at least the configured round-trip cost buffer (spread, commission, and known swap). The candidate must improve the existing stop; otherwise return no suggestion.

## Output contract
Statuses: `WAITING_FOR_ADAPTIVE_ACTIVATION`, `SUGGESTION_READY`, `NO_IMPROVEMENT`, `NO_SUGGESTION`.
Every response includes `mode=SUGGEST_ONLY` and `execution_enabled=false`. A ready proposal includes the old stop, proposed stop, activation threshold, favorable excursion, ATR, and reason codes. The user must approve manually; this module has no execution action.

## Evaluation plan before any UI integration
1. Unit tests for BUY/SELL symmetry, activation boundary, spread/cost buffer, missing swing, invalid quote, and monotonic stop behavior.
2. Replay historical M5/M15/H1 data using only closed candles and executable bid/ask, with spread/commission/slippage/swap.
3. Compare baseline versus advisory counterfactuals: stop-outs avoided, premature stop-outs, retained profit, max adverse excursion, expectancy, and missed TP. Report by pair, session, and SCALP/SWING/MULTI-DAY horizon.
4. Walk-forward and out-of-sample validation; do not promote based on win rate alone.
5. Keep disabled in production until tests and economic validation pass and the user separately approves a later integration.

## Explicit non-goals
No edits to signal generation, initial SL/TP calculation, signal lifecycle/expiry, current ScalpTracker behavior, Meta-Controller, MT4 bridge, broker settings, or APK/UI in this research-only step.


CI note: this staging branch runs the dedicated weekly-news rollover and SMART TRAILING STOP regression tests before release promotion.
