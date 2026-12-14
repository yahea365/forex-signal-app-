# ELIA98 — Operational Research Audit
## AUDIT-148 to AUDIT-158
Date: 2026-12-14
Scope: review of the isolated ELIA98 implementation in PR #91, branch `feature/elia98-isolated-module-20261213`.
Status: research findings and acceptance requirements only. No ELIA QUANT core, production service, Railway deployment, or live trading behavior is changed.

## Evidence boundary
Reviewed:
- `app/quant_lab/elia98/research_manifest.py`
- `app/quant_lab/elia98/research_architecture.py`
- `app/quant_lab/elia98/strategies.py`
- `app/quant_lab/elia98/market_data.py`
- `app/quant_lab/elia98/engine_contracts.py`
- `tests/test_elia98_isolation.py`
- PR #91 description and diff.

The current eight strategy implementations are provisional operational candidates. They are not recovered historical identities of the eight research engines, and they are not empirically accepted.

## Findings

### AUDIT-148 — Engine independence is not established
The eight functions have distinct labels and branches, but several share the same close series, EMA/RSI/ATR inputs and decision evidence. ENGINE-08 explicitly combines trend, RSI and mean-distance components that overlap with ENGINE-01, ENGINE-02 and ENGINE-03. Distinct code paths do not prove incremental information or independent errors.
Required evidence per engine and horizon:
1. Standalone baseline performance on identical point-in-time snapshots.
2. Ablation against a common benchmark.
3. Conditional information gain after conditioning on all other engines.
4. Pairwise and multivariate error dependence, with block-bootstrap confidence intervals.
5. Regime-conditional performance and failure analysis.
6. Separate SCALP, SWING and MULTI-DAY evaluation.
No engine is to be removed or mapped to a historical METHOD on this finding alone.

### AUDIT-149 — Horizon semantics are underspecified
Current frame pairs are SCALP=(M5,M15), SWING=(H1,H4), MULTI_DAY=(H4,D1). The code does not define a precise label end time, maximum holding duration, event endpoint, or whether the output horizon is measured in wall-clock time or bars.
Required: one versioned horizon specification per horizon containing decision timestamp, entry convention, label start, label end, maximum holding time, event/exit rules, and session/weekend handling. Purge length must cover the actual label interval; feature lookback is tracked separately. Embargo is selected by sensitivity testing, not a universal fixed percentage.

### AUDIT-150 — Target and stop distances are not execution-aware
The current strategy code builds stop and targets from ATR multiples (risk=max(1.35*ATR, entry*0.00015); target multiples 1.0, 1.8, 2.7 R). This is a deterministic geometry rule, not evidence of target-hit probabilities or positive net expectancy.
Required: replay executable side prices (BUY entry at Ask, exit at Bid; SELL entry at Bid, exit at Ask), time-ordered ticks or the finest reliable data, spread changes, gaps, slippage, commissions and swap. Where TP and SL occur inside the same unresolved bar, mark ambiguous or resolve with finer data; never assume favorable ordering.

### AUDIT-151 — Confidence must remain non-probabilistic
The current output labels confidence as `HEURISTIC_UNCALIBRATED_SCORE_NOT_PROBABILITY` and clamps scores into a narrow range. Preserve that warning. Do not display these values as probabilities or use them in expected-value calculations.
Required before probability output: define the exact event being forecast, estimate probabilities using training-only calibration, evaluate Brier score/log loss and reliability curves on untouched OOS data, and report uncertainty intervals.

### AUDIT-152 — Validity/expiry rule is not justified by outcome horizon
The current valid-until calculation uses the last bar timestamp plus two frame durations selected from a horizon map. This does not establish that the setup remains valid until then and does not model invalidation, maximum holding time or target-time distribution.
Required: separate forecast horizon, setup invalidation, quote freshness and display freshness. Expiry must be derived from a documented rule and replayed; it must not be a generic substitute for label end time.

### AUDIT-153 — OHLC freshness and continuity require instrument/session-aware policy
The current bar validator applies a broad fixed maximum-age rule and a simplified weekend-gap exception to every timeframe. This may reject legitimate market closures or accept inappropriate gaps.
Required: define expected trading calendar/session per instrument and timeframe; classify scheduled closures separately from missing data; validate timestamp monotonicity, duplicate handling, closed-bar status, OHLC inequalities, and stale-history state. Do not synthesize missing bars.

### AUDIT-154 — Quote spread thresholds are not empirically grounded
The quote validator uses fixed spread caps (EURUSD 0.8 pips, GBPUSD 1.2 pips). These are hard-coded filters, not broker- or regime-calibrated execution costs.
Required: preserve raw Bid/Ask and observed spread; estimate spread distributions by session, volatility regime and event proximity. Any operational cap must be versioned, justified from observed data and sensitivity-tested. Do not treat a cap as total transaction cost.

### AUDIT-155 — Snapshot identity must be deterministic and point-in-time complete
Snapshot identity currently includes the current request time and quote age, so repeated retrievals of identical underlying data can produce different IDs. Conversely, an identifier must cover all inputs used by every engine.
Required: hash canonicalized source payload identities, bar timestamps and values, Bid/Ask timestamps, DXY/news versions, calendar point-in-time timestamps, feature pipeline version and data adapter version. Keep retrieval time as separate metadata. Reproduce the same ID for the same canonical input set.

### AUDIT-156 — Cross-asset and news point-in-time integrity is incomplete
EURUSD, GBPUSD, DXY and calendar data must be aligned to what was actually available at each historical decision timestamp. Current live context annotations alone do not prove historical availability or prevent revised calendar values from entering past decisions.
Required: store event publication/revision/availability timestamps; use historical calendar vintages where available; otherwise mark the affected period unavailable for a point-in-time claim. Synchronize asset snapshots and reject future timestamps.

### AUDIT-157 — Existing tests prove contracts, not scientific validity
Current tests include deterministic synthetic fixtures, 48-slot enumeration, basic price ordering and isolation checks. These are useful software tests but cannot establish predictive skill, engine independence, OOS performance or economics.
Required test layers: unit/property tests; adapter contract tests with recorded provider fixtures; leakage tests; deterministic replay tests; walk-forward; purged/embargo sensitivity; CPCV path analysis where suitable; calibration; execution-cost replay; regime and horizon robustness. Report each status separately as SPECIFIED, IMPLEMENTED, EXECUTED, REPRODUCED or ACCEPTED.

### AUDIT-158 — Output contract is not yet a full probabilistic forecast contract
Current outputs carry side, point entry, stop, three point targets, heuristic score, reason, snapshot ID and a validity timestamp. They do not yet provide entry distribution, target/stop event probabilities, time-to-target distribution, price-path distribution, uncertainty interval, execution probability or expected net value.
Required: add these fields only when each has a precise event definition, estimation method, provenance and validation. Distinguish touch probability, executable fill probability, and net-profitable trade probability. Do not populate unavailable fields with fabricated estimates.

## Operational decision
- Keep the eight provisional strategies as research candidates, not approved historical engines.
- Keep all outputs non-executable and ELIA QUANT isolated.
- Do not infer METHOD-013..036 titles, formulas or engine mappings from these strategy names.
- Do not change 5×12 (60 slots), METHOD-001..070, 12×12 (144 cells), eight engines or three horizons to force a false mapping.
- No empirical validation is claimed by this audit.

## Next execution sequence
1. Freeze a versioned label/horizon specification for each of the three horizons.
2. Build a deterministic point-in-time dataset manifest for EURUSD, GBPUSD, DXY and news.
3. Implement bid/ask-aware event labeling with ambiguous-bar handling.
4. Implement reproducible walk-forward and purged/embargo splits; keep CPCV as a separate path-robustness analysis.
5. Run each engine standalone, then ablation and conditional-information tests on identical snapshots.
6. Add calibration and cost-aware net outcome evaluation only after labels and replay are stable.
7. Keep METHOD historical recovery as a separate provenance track; no provisional strategy is assigned to METHOD-013..036.

## Status
AUDIT-148..158: SPECIFIED_FROM_CODE_REVIEW.
Experimental execution: NOT EXECUTED.
Scientific acceptance: NOT ACCEPTED.
