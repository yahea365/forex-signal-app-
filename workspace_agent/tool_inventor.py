"""Safe, template-constrained invention of new research features.

The inventor emits versioned expression trees, never arbitrary Python. Expressions
can be evaluated without eval/exec and remain research-only until independently tested.
"""
from __future__ import annotations

from copy import deepcopy
from math import isfinite
from typing import Any

_ALLOWED_OPS = {"add", "subtract", "multiply", "divide", "absolute", "minimum", "maximum"}
_ALLOWED_FEATURES = {
    "momentum_5", "momentum_20", "atr14", "realized_volatility_20",
    "efficiency_ratio_20", "trend_strength", "range_position",
    "higher_timeframe_direction", "lower_timeframe_direction",
}


def _validate(node: Any) -> None:
    if not isinstance(node, dict):
        raise ValueError("Expression nodes must be objects")
    if set(node) == {"feature"}:
        if node["feature"] not in _ALLOWED_FEATURES:
            raise ValueError(f"Unknown feature: {node['feature']}")
        return
    op = node.get("op")
    if op not in _ALLOWED_OPS:
        raise ValueError(f"Unsupported operation: {op}")
    required = {"left", "right"} if op in {"add", "subtract", "multiply", "divide", "minimum", "maximum"} else {"value"}
    if set(node) != {"op", *required}:
        raise ValueError("Expression node has unexpected or missing fields")
    if op in {"absolute"}:
        _validate(node["value"])
    else:
        _validate(node["left"])
        _validate(node["right"])


def validate_tool_spec(spec: dict[str, Any]) -> bool:
    if not isinstance(spec, dict) or not spec.get("tool_id"):
        return False
    if spec.get("lifecycle") != "PROPOSED_NOT_TESTED":
        return False
    try:
        _validate(spec["expression"])
    except (KeyError, ValueError, TypeError):
        return False
    return True


def evaluate_expression(expression: dict[str, Any], features: dict[str, Any]) -> float | None:
    """Evaluate the safe expression DSL; missing/non-finite/zero division fails closed."""
    try:
        _validate(expression)

        def evaluate(node: dict[str, Any]) -> float:
            if "feature" in node:
                value = float(features[node["feature"]])
                if not isfinite(value):
                    raise ValueError("non-finite feature")
                return value
            op = node["op"]
            if op == "absolute":
                return abs(evaluate(node["value"]))
            left = evaluate(node["left"])
            right = evaluate(node["right"])
            if op == "add":
                return left + right
            if op == "subtract":
                return left - right
            if op == "multiply":
                return left * right
            if op == "divide":
                if abs(right) < 1e-12:
                    raise ValueError("division by zero")
                return left / right
            if op == "minimum":
                return min(left, right)
            if op == "maximum":
                return max(left, right)
            raise ValueError("unsupported operation")

        result = evaluate(expression)
        return result if isfinite(result) else None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


_TEMPLATES = (
    {
        "tool_id": "ATR_NORMALIZED_MOMENTUM_V1",
        "name": "ATR-normalized momentum",
        "families": ["SCALP", "SWING"],
        "requires": ["momentum_5", "atr14"],
        "expression": {"op": "divide", "left": {"feature": "momentum_5"}, "right": {"feature": "atr14"}},
        "research_question": "Does volatility-normalized short momentum improve entry timing after costs?",
    },
    {
        "tool_id": "EFFICIENCY_WEIGHTED_TREND_V1",
        "name": "Efficiency-weighted trend strength",
        "families": ["SWING", "MULTI_DAY"],
        "requires": ["efficiency_ratio_20", "trend_strength"],
        "expression": {"op": "multiply", "left": {"feature": "efficiency_ratio_20"}, "right": {"feature": "trend_strength"}},
        "research_question": "Does weighting trend strength by path efficiency reduce false trend signals?",
    },
    {
        "tool_id": "MTF_DIVERGENCE_PRESSURE_V1",
        "name": "Multi-timeframe divergence pressure",
        "families": ["SCALP", "SWING", "FUTURE_TURNING_POINT"],
        "requires": ["higher_timeframe_direction", "lower_timeframe_direction"],
        "expression": {"op": "subtract", "left": {"feature": "higher_timeframe_direction"}, "right": {"feature": "lower_timeframe_direction"}},
        "research_question": "Does the magnitude and sign of timeframe disagreement predict continuation failure or reversal?",
    },
    {
        "tool_id": "VOLATILITY_SCALED_RANGE_POSITION_V1",
        "name": "Volatility-scaled range position",
        "families": ["SCALP", "FUTURE_TURNING_POINT"],
        "requires": ["range_position", "realized_volatility_20"],
        "expression": {"op": "divide", "left": {"feature": "range_position"}, "right": {"feature": "realized_volatility_20"}},
        "research_question": "Does volatility-scaled location within the recent range improve turning-point localization?",
    },
)


def invent_research_tools(
    *,
    family: str = "ALL_FAMILIES",
    context_gaps: list[str] | None = None,
    regime: str = "UNKNOWN",
) -> list[dict[str, Any]]:
    """Generate bounded, auditable tool specifications without user approval."""
    gap_tokens = {str(item).upper() for item in (context_gaps or [])}
    selected = []
    for template in _TEMPLATES:
        if family not in {"ALL_FAMILIES", "*"} and family not in template["families"]:
            continue
        spec = deepcopy(template)
        spec.update({
            "version": "1.0.0",
            "target_regime": regime or "UNKNOWN",
            "lifecycle": "PROPOSED_NOT_TESTED",
            "generation_mode": "AUTONOMOUS_TEMPLATE_COMPOSITION",
            "approval_required_for_research": False,
            "live_activation_allowed": False,
            "execution_enabled": False,
            "context_gaps": sorted(gap_tokens),
            "validation_required": [
                "feature_availability_and_timestamp_alignment",
                "baseline_ablation",
                "walk_forward_out_of_sample",
                "multiple_testing_correction",
                "cross_cost_robustness",
            ],
        })
        if validate_tool_spec(spec):
            selected.append(spec)
    return selected


def evaluate_invented_tools(
    specs: list[dict[str, Any]],
    market_intelligence: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Evaluate invented feature expressions on the latest verified timeframe snapshots."""
    by_symbol: dict[str, dict[str, dict[str, Any]]] = {}
    for item in market_intelligence or []:
        if item.get("engine_id") != "MARKET_INTELLIGENCE_PRICE_ACTION":
            continue
        facts = item.get("facts") if isinstance(item.get("facts"), dict) else {}
        by_symbol[str(item.get("symbol") or "UNKNOWN")] = facts.get("timeframes") or {}

    results = []
    for spec in specs or []:
        if not validate_tool_spec(spec):
            continue
        for symbol, frames in by_symbol.items():
            m5 = frames.get("M5") or {}
            m15 = frames.get("M15") or {}
            h4 = frames.get("H4") or {}
            h1 = frames.get("H1") or {}
            low = m5 if m5.get("status") == "AVAILABLE" else m15 if m15.get("status") == "AVAILABLE" else {}
            high = h4 if h4.get("status") == "AVAILABLE" else h1 if h1.get("status") == "AVAILABLE" else {}
            source_timeframe = "M5" if low is m5 and low else "M15" if low is m15 and low else "UNKNOWN"
            def direction(frame: dict[str, Any]) -> float:
                trend = frame.get("trend_structure")
                return 1.0 if trend == "UP" else -1.0 if trend == "DOWN" else 0.0
            features = {
                "momentum_5": low.get("momentum_5"),
                "atr14": low.get("atr14"),
                "realized_volatility_20": low.get("return_volatility_20"),
                "efficiency_ratio_20": low.get("efficiency_ratio_20"),
                "trend_strength": (low.get("adx14") / 100.0) if isinstance(low.get("adx14"), (int, float)) else None,
                "range_position": (low.get("range_position_20") * 2.0 - 1.0)
                                   if isinstance(low.get("range_position_20"), (int, float)) else None,
                "higher_timeframe_direction": direction(high),
                "lower_timeframe_direction": direction(low),
            }
            value = evaluate_expression(spec["expression"], features)
            results.append({
                "tool_id": spec["tool_id"],
                "symbol": symbol,
                "source_timeframe": source_timeframe,
                "value": value,
                "status": "VALUE_AVAILABLE" if value is not None else "INSUFFICIENT_OR_INVALID_FEATURES",
                "lifecycle": "EXPLORATORY_VALUE_ONLY",
                "predictive_validity_established": False,
            })
    return results
