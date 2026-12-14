# ELIA98 — Operational Label and Horizon Contract
## AUDIT-159 to AUDIT-166
Date: 2026-12-14
Branch: `feature/elia98-isolated-module-20261213`
Status: SPECIFICATION ONLY — no runtime code, ELIA QUANT core, production service, Railway deployment, or live execution changed.

## Purpose and evidence boundary
This contract closes the semantic gap identified in AUDIT-149 and supplies the label foundation required before backtesting, calibration, or expected-value claims. It defines what a historical forecast means and how its outcome is observed. It does not claim that any candidate horizon duration, barrier size, strategy, or model is profitable.

The current frame pairs remain:
- SCALP: M5 decision frame, M15 context frame.
- SWING: H1 decision frame, H4 context frame.
- MULTI_DAY: H4 decision frame, D1 context frame.

These pairs define feature/context sampling only. They do NOT, by themselves, define the label holding period.

## AUDIT-159 — Canonical decision time and information cutoff
For each asset, horizon, and forecast instance:
1. `T0` is the timestamp at which the final required decision-frame bar is fully closed AND its data is available to the system. Store both exchange/provider event time and system availability/receipt time.
2. The decision is eligible only after all required features have been computed using records whose availability timestamp is <= T0. A record with event time <= T0 but published/received after T0 is unavailable to that historical decision.
3. Context assets (EURUSD, GBPUSD, DXY) and news/calendar features must be joined as-of T0 using availability time, never by nearest future timestamp or revised final values.
4. The forecast record must persist: decision_time, decision_available_at, source timestamps, bar close timestamps, quote timestamp, data vintage IDs, feature version, and model version.
5. The same canonical inputs and versions must reproduce the same snapshot identity. Retrieval time and quote age are metadata, not identity inputs unless they change the actual source payload.

No same-bar close, future quote, later news revision, or later candle correction may leak into features.

## AUDIT-160 — Entry and label-start convention
A forecast is generated at T0. Its simulated entry is the first valid executable quote strictly AFTER T0:
- BUY: entry at Ask.
- SELL: entry at Bid.
- Exit/mark for BUY: Bid.
- Exit/mark for SELL: Ask.

The quote must pass instrument-specific freshness, market-state, timestamp monotonicity, and spread-observation checks. Store quote event time and availability time. If no valid post-T0 quote exists within the predeclared entry-wait limit, label `NO_ENTRY`; do not backfill with the T0 close or a future convenient price.

The entry-wait limit is a versioned parameter. Its value must be selected from provider latency and execution-data characteristics before OOS evaluation, then frozen for each experiment. Report sensitivity to reasonable alternatives. It is not to be guessed from the observed outcome.

Label observation starts at the entry quote. Price movement before entry is not part of the trade outcome.

## AUDIT-161 — Versioned horizon and maximum holding period
Each horizon requires a versioned policy object with:
- decision timeframe and context timeframe;
- maximum holding duration;
- duration clock: trading-time or wall-clock;
- allowed sessions and closure treatment;
- entry-wait limit;
- target/stop barrier construction version;
- time-exit rule;
- gap and missing-data policy.

The three horizons are distinct policy namespaces: `SCALP`, `SWING`, `MULTI_DAY`. No numeric maximum holding duration is asserted in this document because the available evidence does not establish one. Before any experiment, a candidate duration must be declared for each horizon using a training-only design rationale, frozen before validation, and accompanied by a sensitivity grid. The chosen value must not be selected by maximizing the final OOS result.

Duration clock decision:
- Trading-time is the recommended primary candidate when the intended question is exposure during tradable market time; scheduled market closures pause the clock.
- Wall-clock is a separately reported sensitivity analysis where overnight/weekend elapsed time is part of the risk question.
- The experiment manifest must state which clock is primary. Never mix clocks within a comparison.

Label end:
`T_end = min(first terminal event time, entry_time + frozen maximum holding duration)`, interpreted under the declared duration clock. If a scheduled closure is crossed, apply the declared clock and gap policy; do not create synthetic bars.

## AUDIT-162 — Barriers, first passage, and outcome ontology
For each forecast, persist the exact entry-side price, stop barrier, TP1, TP2, TP3, barrier-construction version, and all parameters used. ATR-based distances are allowed as candidate geometry, but are not probability estimates and are not accepted merely because they exist in current code.

For BUY, barrier touches are evaluated on executable Bid; for SELL, on executable Ask. A touch is not automatically a fill. A gap through a barrier is evaluated at the first available executable quote, with adverse price movement and slippage represented; never assume a fill at a price that was not executable.

Record separate event indicators and times:
- `TP1_REACHED_BEFORE_SL`
- `TP2_REACHED_BEFORE_SL`
- `TP3_REACHED_BEFORE_SL`
- `SL_REACHED`
- `TIME_EXIT_NO_BARRIER`
- `NO_ENTRY`
- `DATA_INVALID`
- `AMBIGUOUS_PATH`

TP1/TP2/TP3 are nested reach events, not mutually exclusive classes: a path reaching TP3 ordinarily also reached TP1 and TP2. For mutually exclusive summary classes, record the deepest target reached before stop/time exit (NONE, TP1_ONLY, TP2, TP3), plus whether SL occurred before or after any target. Preserve full event timestamps so partial-exit policies can be replayed independently.

The primary competing event is the first terminal barrier (SL or terminal target selected by the pre-registered trade policy) or time exit. If the experiment evaluates each target separately, report each target's cumulative-incidence event definition explicitly. Do not mix these definitions in one probability field.

If TP and SL could both have occurred within the same OHLC bar and ordering cannot be established:
1. resolve from finer time-ordered bid/ask data if available;
2. otherwise label `AMBIGUOUS_PATH` for that sample/event;
3. never assume TP-first or SL-first.
A lower timeframe OHLC bar is not necessarily sufficient if both barriers remain inside that bar.

## AUDIT-163 — Touch, fill, and net-profit are different labels
Maintain three distinct estimands:
1. Barrier-touch probability: market-side executable quote reaches the barrier under the declared observation rule.
2. Execution/fill probability: a specified order type and execution model would actually fill, accounting for latency, spread, queue/marketability assumptions and slippage evidence.
3. Net-profitable trade probability: realized strategy P&L after all applicable costs is positive under a fully specified position-sizing and exit policy.

A barrier touch cannot be reported as a fill probability. A fill cannot be reported as a net-profit probability. No such probabilities are emitted until labels, estimator, calibration, and OOS evaluation are complete.

## AUDIT-164 — Costs, partial exits, and realized economics
Use executable bid/ask prices for entry and exit, so spread is already represented in the price difference. Do not subtract spread a second time.

Net P&L must separately account for:
- commissions and broker fees using the applicable contract/account schedule;
- slippage using a declared, evidence-based model or observed fills;
- swap/financing for positions held across rollover;
- conversion to account currency using point-in-time conversion data where needed;
- partial fills, partial exits, and position-size constraints if those are part of the tested policy.

If a cost component is unavailable, mark the economic result incomplete; do not silently set it to zero. Report gross price outcome and net outcome separately. Every cost model has a version and sensitivity analysis. Backtest costs must not use future realized spreads or future volatility to set a decision-time estimate.

## AUDIT-165 — Sessions, closures, gaps, and invalid data
The calendar policy is instrument- and provider-specific and versioned. Distinguish:
- scheduled closure (clock behavior follows horizon policy);
- unexpected provider outage or missing interval;
- stale quote/bar;
- market halt or provider market-state closed;
- weekend/holiday reopening gap;
- timestamp duplication, reversal, or correction.

No synthetic candles or interpolated executable prices are permitted. For a gap across a barrier, use the first valid post-gap executable quote and the adverse-gap rule. If the path cannot be reconstructed, label the affected event as unknown/ambiguous and exclude it from the relevant estimand with an explicit exclusion count.

Do not forward-fill DXY, news, or quote observations into a historical decision when their point-in-time availability is not proven. Missing context is represented as missing with a reason code, not fabricated.

## AUDIT-166 — Split integrity and acceptance prerequisites
For every sample, persist its full information interval:
- feature interval start/end;
- decision timestamp;
- entry timestamp;
- label observation start/end;
- terminal event timestamp, if any.

Purging must remove training samples whose label intervals overlap the validation/test interval, including boundary overlap under the declared timestamp convention. Feature lookback overlap is tracked separately and evaluated as a dependence/leakage risk; it is not silently conflated with label overlap.

Embargo is not a universal percentage. Pre-register a sensitivity grid informed by label duration, feature memory and residual dependence. Report results across the grid. Walk-forward is the chronological primary evaluation. Purged/embargo splits address overlap/leakage. CPCV, if used, is a separate path-robustness analysis and must not be described as a substitute for chronological deployment simulation.

Preprocessing, feature selection, normalization, barrier tuning, model selection, calibration and threshold selection are fitted only on each training partition. All assets sharing a decision clock must obey synchronized time boundaries. Failed trials and parameter searches are logged.

## Required label schema
Minimum immutable record:
- sample_id, asset, horizon, policy_version;
- decision_time, decision_available_at;
- entry_time, entry_quote_id, entry_side_price, direction;
- feature_interval_start/end, data_vintage_ids, snapshot_id;
- stop_price, tp1_price, tp2_price, tp3_price, barrier_version;
- label_start, label_end, terminal_event, terminal_event_time;
- tp1/tp2/tp3 reached flags and timestamps;
- sl_reached flag and timestamp;
- deepest_target_before_exit;
- ambiguity/data-invalid/no-entry reason codes;
- gross_pnl, commission, slippage, swap, conversion_cost, net_pnl;
- execution_model_version, cost_model_version;
- source/data/feature/model versions.

Unknown values remain null with reason codes. They are never replaced with zero, false, or synthetic estimates unless the field's semantics explicitly require that value.

## Required test suite before experimental execution
1. Strict post-T0 entry test; same-timestamp quote rejected.
2. Availability-time test; late-published historical records rejected.
3. Side-price tests for BUY/SELL entry and exit.
4. TP/SL ordering tests, including both barriers in one bar -> ambiguous absent finer data.
5. Gap-through-stop and gap-through-target tests using first executable quote.
6. Scheduled closure versus missing-data tests.
7. No synthetic bar/price test.
8. Deterministic replay and canonical snapshot identity test.
9. Cost accounting test proving spread is not double-counted.
10. Missing commission/slippage/swap must not silently become zero.
11. Label interval overlap and purge-boundary tests.
12. Training-only preprocessing and calibration leakage tests.
13. Nested target event consistency tests (TP3 implies TP2 and TP1 reached).
14. Horizon policy immutability and OOS freeze tests.

## Gate status
- AUDIT-159: SPECIFIED — canonical point-in-time decision boundary.
- AUDIT-160: SPECIFIED — executable post-decision entry.
- AUDIT-161: SPECIFIED — horizon policy contract; numerical durations remain UNRESOLVED pending training-only design and frozen preregistration.
- AUDIT-162: SPECIFIED — barrier/event ontology and ambiguous path handling.
- AUDIT-163: SPECIFIED — touch/fill/net-profit estimands separated.
- AUDIT-164: SPECIFIED — cost accounting and incomplete-cost handling.
- AUDIT-165: SPECIFIED — session, closure, gap and missing-data policy.
- AUDIT-166: SPECIFIED — interval-aware purge and evaluation integrity.

Implementation: NOT IMPLEMENTED by this document.
Experimental execution: NOT EXECUTED.
OOS validation: NOT EXECUTED.
Scientific acceptance: NOT ACCEPTED.

## Next operational work
1. Convert this contract into typed schemas and pure label/replay functions behind the isolated ELIA98 module.
2. Add deterministic synthetic edge-case fixtures strictly for software correctness, plus recorded real provider fixtures for adapter contracts.
3. Implement a point-in-time dataset manifest with source availability and vintage provenance.
4. Implement event replay on bid/ask tick data; if only OHLC exists, preserve ambiguity.
5. Implement walk-forward/purge/embargo split generation from actual sample intervals.
6. Run reproducible experiments only after all preceding tests pass. Report each state as SPECIFIED, IMPLEMENTED, EXECUTED, REPRODUCED or ACCEPTED.
7. Keep the historical METHOD ledger and all unresolved identities separate from these operational label definitions.
