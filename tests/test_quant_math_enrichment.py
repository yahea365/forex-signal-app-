from __future__ import annotations

import math

import pytest

from app.quant_lab.math_enrichment import (
    cumulative_momentum,
    derivatives,
    dominant_cycle,
    enrich,
    entropy,
    hurst_exponent,
    kalman_velocity,
)


def test_enrichment_is_diagnostic_only_and_finite():
    closes = [1.10 + i * 0.0001 for i in range(160)]
    result = enrich(closes)
    assert result["state"] == "DIAGNOSTIC_ONLY"
    assert result["trade_vote"] is False
    assert result["execution_enabled"] is False
    assert math.isfinite(result["derivatives"]["velocity"])
    assert result["entropy"] is not None


def test_cumulative_momentum_uses_net_change():
    closes = [1.0, 1.1, 1.05, 1.2]
    assert cumulative_momentum(closes, 3) == pytest.approx(0.2)


def test_short_series_returns_safe_unknowns():
    assert hurst_exponent([1.0, 1.1, 1.2]) is None
    assert entropy([1.0, 1.1, 1.2]) is None
    assert dominant_cycle([1.0, 1.1, 1.2]) is None
    assert kalman_velocity([1.0, 1.1])["velocity"] == 0.0


def test_non_finite_prices_are_rejected():
    with pytest.raises(ValueError):
        derivatives([1.0, float("nan"), 1.2])
