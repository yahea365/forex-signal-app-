# Research Milestone 14 — Auditable Shadow Replay Timing and Costs

## Implemented

- Replay timestamps must be ISO-8601 with explicit timezone and are normalized
  to UTC before filtering or elapsed-time calculations.
- OHLC bars require finite positive prices and internally consistent high/low/close.
- Duplicate bar timestamps are rejected. Bars are evaluated in timestamp order.
- Optional maximum inter-bar/entry-to-first-bar gap causes an unresolved result
  rather than silently accepting a stale or incomplete path.
- Stop/target geometry is validated against LONG/SHORT direction.
- Ambiguous same-bar stop and target touches remain unresolved.
- Swap/financing is prorated using actual elapsed UTC time from entry to exit,
  not a fabricated conversion from the number of bars.
- Spread, commission, and slippage must be finite and non-negative; swap may be
  signed to represent a debit or credit when the source convention supports it.

## Cost-model limitations

- The replay uses caller-supplied spread, commission, slippage, and swap inputs.
  It does not infer broker-specific fees, bid/ask execution, market impact,
  partial fills, financing calendars, or rollover triple-swap rules.
- The swap prorating rule is a transparent research convention. It must be
  replaced or validated against the target broker's actual financing schedule
  before any economic claim is made.
- The supplied spread/commission/slippage values must be defined consistently
  as total round-trip costs by the upstream cost-model contract.
- No missing bar, quote, or execution price is synthesized.

## Safety and tests

All outputs remain Shadow research results. Replay does not authorize signal
delivery or trade execution. Tests cover timezone validation, duplicate bars,
maximum-gap fail-closed behavior, directional price geometry, and actual elapsed
time for financing cost.
