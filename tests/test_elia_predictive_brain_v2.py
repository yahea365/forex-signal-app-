import numpy as np
import pytest

from research.elia_predictive_brain_v2 import temperature_scale, fit_temperature


def test_temperature_one_preserves_probabilities():
    p = np.array([[0.7, 0.2, 0.1], [0.1, 0.2, 0.7]])
    assert np.allclose(temperature_scale(p, 1.0), p)


def test_temperature_output_is_normalized_and_finite():
    p = np.tile([0.8, 0.1, 0.1], (120, 1))
    q = temperature_scale(p, 1.7)
    assert np.isfinite(q).all()
    assert np.allclose(q.sum(axis=1), 1.0)


def test_temperature_rejects_bad_inputs():
    with pytest.raises(ValueError):
        temperature_scale(np.ones((4, 2)), 1.0)
    with pytest.raises(ValueError):
        temperature_scale(np.ones((4, 3)), 0.0)


def test_fit_temperature_requires_minimum_calibration_rows():
    with pytest.raises(ValueError):
        fit_temperature(np.tile([0.6, 0.2, 0.2], (20, 1)), np.zeros(20, dtype=int))


def test_fit_temperature_returns_positive_temperature():
    p = np.tile([0.7, 0.2, 0.1], (120, 1))
    y = np.tile([-1, 0, 1], 40)
    t, raw, scaled = fit_temperature(p, y)
    assert 0.0 < t
    assert raw >= 0 and scaled >= 0
