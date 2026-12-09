import math

from app.regime_hmm_v1 import infer_regime


def test_hmm_abstains_when_history_is_too_short():
    result = infer_regime([0.0001] * 40)
    assert result["state"] == "UNKNOWN"
    assert result["direction"] == "NEUTRAL"
    assert result["execution_enabled"] is not True


def test_hmm_returns_normalized_finite_posterior():
    values = []
    for i in range(420):
        if i < 140:
            values.append((0.00002 if i % 2 else -0.00002))
        elif i < 280:
            values.append(0.00018 + (0.00004 if i % 3 else -0.00003))
        else:
            values.append(0.0005 if i % 2 else -0.00048)
    result = infer_regime(values)
    probs = result["probabilities"]
    assert result["state"] in {"RANGE", "TREND", "STRESS"}
    assert set(probs) == {"RANGE", "TREND", "STRESS"}
    assert all(isinstance(v, float) and math.isfinite(v) and 0 <= v <= 1 for v in probs.values())
    assert abs(sum(probs.values()) - 1.0) < 0.002
    assert result["execution_enabled"] is False


def test_hmm_is_deterministic_for_same_closed_history():
    values = [0.0001 * math.sin(i / 5.0) for i in range(250)]
    assert infer_regime(values) == infer_regime(values)
