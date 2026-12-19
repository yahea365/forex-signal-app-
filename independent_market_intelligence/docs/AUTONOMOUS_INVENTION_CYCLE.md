# Autonomous Invention Cycle — Research-Only Contract

This branch is isolated research work. It does not modify ELIA QUANT runtime,
signal delivery, trade execution, Railway configuration, or any production branch.

## Cycle

1. **Scientific-gap detector** finds explicitly logged mathematical, statistical,
   causal, or methodological gaps. It requires evidence IDs and a measurable target.
2. **Performance-gap detector** only reacts to a closed-outcome, OOS,
   net-of-cost summary with a sufficient sample and preregistered floor.
3. **Market-behavior-gap detector** turns observed but currently unmodeled market
   behavior into a testable research need.
4. **Invention composer** enumerates bounded multi-disciplinary combinations of
   indicators, statistical methods, scientific methods, models, and transforms.
   Each candidate records component versions, context, needs, hypothesis, baseline,
   and preregistration. It refuses to mix family/symbol/session/regime/snapshot.
5. **Scientific evaluator** checks math, statistics, OOS, leakage, temporal alignment,
   all economic costs, baseline comparison, reproducibility, multiple-testing
   correction, and independent holdout. It returns explicit failure reasons.

## Status boundaries

- Generated candidates are hypotheses, not discoveries or proven edge.
- VALIDATION_CANDIDATE means supplied evidence passed the coded research gates;
  it is not production approval, live readiness, or a profitability guarantee.
- The evaluator always sets production_promotion=false.
- The cycle reports SHADOW_RESEARCH_ONLY; signal delivery and trade execution
  remain disabled.
- A later human-governed, separately implemented approval workflow is required
  before any strategy could enter an operational engine.

## Scope isolation

Every run is constrained to one of SCALP, SWING, MULTI_DAY, or
FUTURE_TURNING_POINT and one complete context. Cross-family performance aggregation
or shared model selection must not silently affect family decisions.

## Run locally

From the repository root, with the project test dependencies installed:

    python -m pytest independent_market_intelligence/tests/test_invention_cycle.py

This command is a suggested test invocation, not a claim that CI or local tests
have already passed. This commit has no GitHub Actions check run attached yet.