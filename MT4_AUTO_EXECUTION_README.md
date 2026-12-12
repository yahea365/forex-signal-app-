# ELIA QUANT — MT4 automatic execution

## Current implementation in this branch
- `mt4/ELIA_QUANT_AutoTrader.mq4`: MT4 Expert Advisor.
- `app/quant_lab/mt4_bridge.py`: authenticated signal queue, persistent SQLite ledger, lease expiry and account-bound acknowledgements.
- `app/quant_lab/api.py`: mounts the bridge endpoints and queues only Meta-Controller decisions explicitly marked `ACTIVE`. WATCHLIST, REVIEW, REJECTED, statistical forecasts, predictive models, DXY and news context do not create executable orders.
- `Dockerfile.mt4` and `app/quant_lab/mt4_app.py`: optional standalone bridge service; the current integration path mounts the router into the ELIA QUANT API.

## Required Railway configuration
1. Keep the ELIA QUANT API on its existing staging branch until all tests pass.
2. Add a persistent volume mounted at `/data`.
3. Set `ELIA_MT4_TOKEN` to a new random secret of at least 32 bytes. Never put this value in GitHub or source code.
4. The MT4 EA uses this same token as its bearer token. The optional external `POST /mt4/signals` endpoint also requires a separate `ELIA_SIGNAL_INGEST_TOKEN`.
5. The EA's `ELIA_API_BASE` must be the ELIA QUANT API origin, e.g. the staging Railway host, without a path suffix. Add that HTTPS origin to MT4 Tools → Options → Expert Advisors → Allow WebRequest.

## Signal execution rules
- The queue is populated only from the eight-core engine's Meta-Controller `ACTIVE` decisions. The queue checks symbol, cycle, direction, entry, stop and first target. USDJPY must also pass its explicit price/quote eligibility guard.
- A deterministic signal fingerprint prevents repeat publication of the same setup.
- Signals expire; delivery is leased to an MT4 account and acknowledgement from a different account is rejected.
- The EA checks source, symbol, expiry, cycle, current spread, entry drift, stop/target geometry, stop distance, margin and position count before sending an order.
- Risk sizing is independent for scalp, swing and multi-day. A calculated volume below broker minimum is rejected rather than rounded up and exceeding the configured risk.
- Total equity guard defaults to reference capital $10,000, total profit target +20%, total max loss -15%. Daily and weekly equity stops are separately configurable. These limits pause new entries; they do not forcibly close existing positions.
- Break-even and trailing management continue for open EA positions even while new entries are paused.

## Important deployment and platform facts
- The EA is an `.mq4` source file. It must be compiled to `.ex4` in MetaEditor for the broker's MT4 terminal. This environment has not compiled it; no compile success is claimed.
- MT4 execution requires a running MT4 terminal on a Windows computer or VPS. An Android APK cannot host an MT4 Expert Advisor by itself; an Android app can be a monitoring/configuration client.
- No APK is built by this branch. No broker account is connected, and no demo/live order has been sent.
- Broker symbol suffixes are handled for common suffix formats by polling the first six symbol characters, while orders are sent on the chart's actual broker symbol. Prefix-style broker symbols still need explicit mapping.
- Validate broker tick-size/tick-value, stop/freeze levels, lot steps, margin, requotes, execution mode and symbol contract on demo before any live use.
- Before unattended use, complete request signing/replay protection, account registration and token rotation, multi-terminal position reconciliation, server-side risk enforcement, partial-fill handling and emergency close-all controls.

## Tests
Run:
```bash
pytest -q tests/test_mt4_bridge_contract.py
```
The contract tests cover credentials, queue delivery, expiry/idempotency behavior, account-bound acknowledgement and ACTIVE-only publishing. A MetaEditor compile and broker-specific MT4 demo forward test remain mandatory.
