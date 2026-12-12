# ELIA QUANT MT4 Auto Execution — implementation branch

This branch adds an MT4 Expert Advisor and a separately mountable FastAPI bridge.
It does **not** change production. It is not a compiled APK or a verified live-trading release.

## Components
- `mt4/ELIA_QUANT_AutoTrader.mq4`: MT4 EA. Only accepts `source=elia_quant`, supports scalp/swing/multiday, configurable lot sizing, SL/TP, spread cap, max positions, break-even and trailing.
- `app/quant_lab/mt4_bridge.py`: authenticated signal queue, account heartbeat, expiry and idempotent execution acknowledgements.

## Required integration
1. Add `from app.quant_lab.mt4_bridge import router as mt4_router` and `app.include_router(mt4_router)` in the actual FastAPI app factory.
2. Set independent random secrets `ELIA_MT4_TOKEN` and `ELIA_SIGNAL_INGEST_TOKEN` (at least 24 chars); set `ELIA_MT4_DB` to a persistent Railway volume path.
3. Only publish signals from the ELIA QUANT signal lifecycle after its normal validation. Never accept user/browser-originated signal payloads.
4. In MT4, compile the EA in MetaEditor, allow the HTTPS host under Tools > Options > Expert Advisors > Allow WebRequest, and configure URL/token. Do not commit credentials.
5. Verify symbol suffix mapping, contract size, tick value, digits, stop/freeze levels, hedging/netting behavior and broker execution rules on each broker.

## Safety and known limitations before release
- EA is **not enabled for unattended live trading by default**: it requires the operator to configure a valid HTTPS URL and token.
- The daily equity guard pauses new entries after the configured daily gain/loss boundary; it does not forcibly close positions.
- EA currently polls only the chart symbol. Attach one EA per traded symbol, and verify broker symbol names before use.
- Account demo/live selection is configurable. No forced demo-only lock is imposed; live use is an explicit operator setting.
- MT4 terminal must remain online. The EA cannot run if terminal/VPS is offline.
- API authentication currently uses bearer tokens over HTTPS; production hardening still needs per-account token provisioning/rotation, request signing, replay protection, account allow-listing, and rate limiting.
- Poll/ack concurrency needs a reservation/lease design before multi-terminal production use. The current queue must be treated as single-consumer per symbol.
- The current bridge does not generate trading signals. It transports ELIA-originated validated signals only.
- No APK is built by this branch. No broker connection, order execution, strategy performance, or installability is claimed until compiled and tested on MT4 demo.

## Test plan
- Python: run project pytest and add bridge tests for auth, expiry, duplicate IDs, wrong symbol, duplicate ack, and account mismatch.
- MT4: compile with current MetaEditor; Strategy Tester; then demo forward-test including requotes, disconnect/reconnect, partial fills, market closed, spread spikes, 3/5 digit and JPY symbols.
- Validate risk calculations against broker tick value and tick size before enabling position sizing.
