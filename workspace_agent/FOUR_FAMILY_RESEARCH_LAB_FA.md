# Workspace Four-Family Research Lab (isolated)

This package is separate from the live Workspace signal path. It reads checked-in historical bid/ask CSVs, writes a report artifact, and never imports or changes operational signal engines, cards, Telegram delivery, API routes, or execution settings.

## Scope
- Four families tested separately: SCALP, SWING, MULTI_DAY, FUTURE_TURNING_POINT.
- EURUSD and GBPUSD only, where paired M15 bid/ask history is present.
- M15 is the smallest verified timeframe in this dataset. SCALP therefore uses M15, not M5.
- H1, H4 and D1 bars are aggregated only from complete, contiguous M15 blocks.
- USDJPY is excluded until verified paired history and pip/tick-value contract are supplied.

## Method
- Signals use closed bars only; entry is the next bar open.
- Long entries use ask and exits use bid; short entries use bid and exits use ask.
- Fully flat bid or ask bars are excluded conservatively as potentially stale/synthetic; their count is reported.
- Stop/target same-bar ambiguity is resolved against the strategy (stop-first).
- A small predeclared parameter grid is evaluated in three chronological walk-forward test folds.
- Spread is represented by paired bid/ask bars. Commission, slippage and swap are sensitivity assumptions, not verified broker costs. CSV provider provenance remains unverified.
- Outputs include win rate, expectancy, profit factor, drawdown, trade count, and ambiguous outcomes.
- The script does not trade; it produces research-only candidate rankings.

## Run
Run: python scripts/workspace_four_family_lab.py
Output: research-artifacts/four_family_research_report.json

No report grants operational approval. A candidate needs a separate untouched final holdout, sufficient independent trade count, verified transaction costs, robustness across regimes and a human-reviewed research gate.
