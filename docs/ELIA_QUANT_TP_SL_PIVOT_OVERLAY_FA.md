# ELIA QUANT — Independent TP/SL pivot-pullback overlay

## Safety / scope
- New module: `app/quant_lab/tp_sl_pivot_overlay.py`.
- Only runs on a result already marked `SIGNAL`; it does not create, reject, or filter entries.
- Preserves status, side, entry, signal ID, signal engines, data sources and execution-disabled state.
- Recalculates stop/target levels only; original values remain available in Git history and overlay status.
- Uses validated closed candles, confirmed local swing pivots, ATR(14), a pivot buffer of max(0.25 ATR, 1.5 pip), reward hurdles of 1.8R/2.6R/3.4R, and cost add-on for spread + round-turn commission + slippage.
- Insufficient/malformed history or invalid inputs leave existing levels untouched.
- No fixed universal pip values; pair pip size is respected, including USDJPY.

## Activation plan
1. Add unit/regression coverage.
2. Integrate in the signal service only after the current SIGNAL result is complete, using the same mode timeframe bars and actual quote spread.
3. Keep a feature flag default OFF until historical paired Bid/Ask comparison is run.
4. Compare baseline vs overlay on identical signal entries, same data partitions, execution side Bid/Ask, conservative same-bar TP/SL ordering, gap handling, round-turn commission, slippage and swap where held overnight.
5. Report win rate, net expectancy, profit factor, mean win/loss, cost share, drawdown, TP1/2/3/SL/expiry/ambiguous outcomes, and per-horizon/pair breakdown.
6. Only activate if out-of-sample results improve net expectancy without unacceptable drawdown. No claim of profitability before test results.

## Important
The module is a research candidate, not an already validated live change. Historical OHLC touch does not establish a broker fill or realized P/L.
