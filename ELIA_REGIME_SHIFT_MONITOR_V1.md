# ELIA Regime Shift Monitor V1

Research-only sequential regime evidence module.

- Two-sided standardized CUSUM monitors persistent positive/negative return shifts.
- EWMA variance independently flags volatility expansion/contraction.
- Baseline is frozen before the monitored tail; only closed OHLC bars are consumed.
- No probabilities, entries, targets, stops, broker order-flow claims or execution.

Thresholds are initial heuristics, not optimized or calibrated. Validate with chronological walk-forward, multiple market regimes, Bid/Ask costs and false-alarm/lead-time analysis before integration. A detected shift is not proof of a trend reversal.
