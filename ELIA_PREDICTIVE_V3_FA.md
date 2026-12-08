# ELIA Predictive Engine V3 — research branch

This module adds independent move-readiness, directional ranking, regime context,
entry triggers and ATR-based risk geometry for scalp (M5/M15), swing (H1) and
multi-day (H4/D1) horizons. Scalp is not vetoed by H4/D1. Swing late-extension
checks downgrade exhaustion entries to EARLY. Scores are heuristic ranks, not
calibrated probabilities. Closed OHLC bars only. Research only; no live app,
server or execution integration. Validate with walk-forward, bid/ask costs and
forward-paper before considering integration.
