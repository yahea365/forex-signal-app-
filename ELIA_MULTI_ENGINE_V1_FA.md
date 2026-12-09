# ELIA Multi-Engine V1 — Research Integration Contract

## Purpose
A first orchestration layer that keeps independent technical, statistical,
regime, and external-context engines visible in one response. It is research
only and is not connected to production or Android.

## Engines
- Technical: ELIA Indicator V2 (scalp, H1 swing, H4/D1 multi-day context,
  candle/structure/sweep/pre-move/scenario features).
- Statistical: First-Passage analogue outcomes per configured timeframe.
- Regime: CUSUM directional-shift evidence and EWMA volatility state.
- Fundamental context: macro, scheduled/unscheduled news, and cross-market
  indices/DXY payload slots. Payloads are displayed only with explicit source,
  timestamp and verified=true. This module does not fetch or verify providers.

## Important boundaries
- Analogue frequencies are not calibrated probabilities.
- Regime events do not prove a reversal.
- News/macro/index context does not override technical direction.
- No provider integration, no live data freshness check, no broker Bid/Ask
  execution model, no walk-forward evidence and no trading signal authorization.
- trade_execution=false; orders_sent=0.

## Next implementation gates
1. Add provider adapters for economic calendar, news, DXY/yields/rates and
   macro actual-vs-consensus surprises with source, release time, received time,
   revision and freshness metadata.
2. Add immutable forecast history and reasoned revision/invalidity events for
   6h, 24h, 3d, 7d and 14d horizons.
3. Build purged chronological Bid/Ask walk-forward, costs and baselines.
4. Run all unit/contract tests and CI; no production integration until evidence.
5. Connect only validated outputs to app/backend; then Android build and device QA.
