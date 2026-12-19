# Research Milestone 24 — Adaptive Market Intelligence Orchestrator

## Objective
Add the first executable research-only implementation of the requested central
decision engineer, independent specialist contracts, four isolated strategy
families, exact session/event/regime tool scoping, and self-audit-driven invention
requests.

## Implemented
- Six executable evidence-driven specialist processors now calculate price-structure
  trend efficiency, volatility/spread/liquidity quality, currency-strength/DXY/rate
  context, event surprise context, cross-asset confirmation, and session/candle
  alignment. They require explicit raw feature bundles and provenance, reject
  lookahead, and emit family/context-bound assessments. These are deterministic
  baseline analyzers, not trained AI models or live data collectors.
- Six mandatory specialist contracts per family: price/structure, volatility/liquidity,
  macro/indices, news/events, cross-asset context, and session/calendar. Assessments
  are bound to an exact market-context fingerprint; cross-family reuse and stale-
  context reuse are rejected.
- Explicit market context with timezone-aware candle windows and economic event
  timestamps. Missing, stale, future, or unsupported context fails closed.
- Four independent families: SCALP, SWING, MULTI_DAY, FUTURE_TURNING_POINT.
- Each family supports its own base decision policy plus optional session/event/regime
  overrides. More-specific policies win; equal-specificity overlaps are rejected.
  Initial confidence/quality thresholds are conservative engineering defaults, not
  empirically calibrated win-rate guarantees; they must be tuned with walk-forward data.
- Versioned tool profiles with family, session, event-state, regime, sample-size,
  net-expectancy, win-rate, profit-factor, evidence-bundle and limitation fields.
- Every tool profile is atomic to exactly one family, one session, one event state,
  and one regime; pooled multi-session/event/regime performance cannot authorize
  cross-scope reuse.
- Tool selector only chooses APPROVED tools with sufficient OOS samples, positive
  net expectancy, PF > 1, exact session/event/regime/family scope, and a populated
  approval artifact ID/hash, evaluator ID, and timezone-aware approval timestamp.
- `run_market_intelligence_cycle` wires all specialist processors into the central
  arbiter for one complete four-family research pass. Central engineer is the only
  decision arbiter. Specialists cannot issue signals.
  Median signed confidence and evidence quality are used to reduce domination by
  one extreme specialist. Missing macro, cross-asset, liquidity, source quorum,
  specialist coverage, or tool scope blocks candidate status.
- Self-audit groups closed net outcomes by tool × family × session × event state ×
  regime. Duplicate evidence is rejected. SQLiteToolOutcomeMemory persists outcomes
  in an append-only table with update/delete triggers. `SQLiteToolRegistry` also
  stores versioned tool IDs and exact scope in an append-only, content-hashed
  registry; metric refresh is restricted
  to an atomic tool/family/session/event/regime scope and never auto-promotes tools.
- When no suitable tool or specialist coverage exists, an immutable-ID research
  invention request describes the capability gap.
- All outputs are research-only; signal delivery and order execution are hard false.

## Important boundaries
This milestone does not connect real market feeds, broker calendars, news vendors,
central-bank data, exchange schedules, or execution systems. It does not claim
that any specialist is an implemented AI model. The six contracts are interfaces
for independently developed agents. Candle windows and event states must be
provided by authenticated upstream collectors; timestamps alone do not prove
source authenticity. Approval-artifact metadata is a traceability requirement,
not a cryptographic signature or proof that an evaluator is trusted. Tool approval
must be produced by the existing independent scientific evaluator and must not be
inferred from this selector.

The current implementation is a deterministic orchestration layer, not a claim
of complete market awareness or guaranteed win rate. It does not generate actual
trade signals, does not send notifications, and cannot prove a target win rate
without representative historical and live-shadow evidence.

## Next required milestones
1. Bind real, independently timestamped feeds and economic calendars with source
   authentication and outage/staleness controls.
2. Add validated outcome-ledger ingestion and link every approved tool profile
   to evaluator-issued approval artifacts.
3. Add walk-forward session/event/regime-specific re-evaluation and minimum
   sample/uncertainty controls before any tool can be marked APPROVED. The current
   persistent memory reports metrics but does not independently approve tools.
4. Add explicit candle schedule definitions per instrument/timeframe/exchange and
   daylight-saving transitions.
5. Add specialist implementations and calibration; these interfaces alone are
   not specialist intelligence.
6. Replace/augment deterministic specialist baselines with independently trained,
   calibrated models only after data licensing, walk-forward tests, and per-family
   evaluation; no model is assumed to exist merely because its interface exists.
7. Extend invention lifecycle so each invention request is preregistered,
   composed, independently evaluated, and versioned before use.
