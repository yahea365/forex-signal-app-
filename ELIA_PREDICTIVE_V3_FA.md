# ELIA Predictive Engine V3 — research branch

This module adds independent move-readiness, directional ranking, regime context,
entry triggers and ATR-based risk geometry for scalp (M5/M15), swing (H1) and
multi-day (H4/D1) horizons. Scalp is not vetoed by H4/D1. Swing late-extension
checks downgrade exhaustion entries to EARLY. Scores are heuristic ranks, not
calibrated probabilities. Closed OHLC bars only. Research only; no live app,
server or execution integration. Validate with walk-forward, bid/ask costs and
forward-paper before considering integration.


## Signal source badge
Every scalp, swing and multi-day item carries the same compact source marker:
- visible text: **Elia** (or compact **ELIA** badge)
- color: blue `#168BFF`
- placement in Android signal cards: directly below the large signal heading, small type;
- keep it visually secondary so it identifies the originating engine without cluttering the signal.
This marker is source metadata; it does not change signal logic or scoring.
