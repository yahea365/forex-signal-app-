import pytest

from app.research.baseline_bootstrap import PairedNetOutcome, compare_against_baseline


def sample(n=120, edge=2.0):
    return [PairedNetOutcome(f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
                             1.0 + edge + (0.5 if i % 2 else -0.5), 1.0) for i in range(n)]


def test_paired_block_bootstrap_detects_large_stable_net_edge_deterministically():
    rows = sample()
    first = compare_against_baseline(rows, block_length=5, bootstrap_samples=1200,
                                     minimum_observations=100, seed=7)
    second = compare_against_baseline(rows, block_length=5, bootstrap_samples=1200,
                                      minimum_observations=100, seed=7)
    assert first == second
    assert first["mean_paired_net_edge_bps"] == 2.0
    assert first["ci_lower_bps"] > 0
    assert first["positive_edge_supported"] is True
    assert first["research_only"] is True


def test_paired_bootstrap_rejects_bad_timestamps_duplicates_and_nonfinite_values():
    with pytest.raises(ValueError, match="explicit timezone"):
        compare_against_baseline([PairedNetOutcome("2026-01-01T00:00:00", 2, 1)] * 100,
                                 block_length=2, minimum_observations=2)
    duplicate = [PairedNetOutcome("2026-01-01T00:00:00Z", 2, 1),
                 PairedNetOutcome("2026-01-01T00:00:00+00:00", 2, 1)]
    with pytest.raises(ValueError, match="Duplicate"):
        compare_against_baseline(duplicate, block_length=1, minimum_observations=2)
    invalid = [PairedNetOutcome(f"2026-01-{1+i:02d}T00:00:00Z", float("nan"), 1)
               for i in range(2)]
    with pytest.raises(ValueError, match="finite"):
        compare_against_baseline(invalid, block_length=1, minimum_observations=2)


def test_paired_bootstrap_rejects_small_samples_and_invalid_configuration():
    with pytest.raises(ValueError, match="INSUFFICIENT"):
        compare_against_baseline(sample(10), block_length=2, minimum_observations=20)
    with pytest.raises(ValueError, match="block_length"):
        compare_against_baseline(sample(20), block_length=21, minimum_observations=2)
    with pytest.raises(ValueError, match="1000"):
        compare_against_baseline(sample(20), block_length=2, bootstrap_samples=100,
                                 minimum_observations=2)


def test_paired_bootstrap_does_not_claim_positive_edge_when_candidate_underperforms():
    rows = sample(edge=-2.0)
    result = compare_against_baseline(rows, block_length=4, bootstrap_samples=1200,
                                      minimum_observations=100)
    assert result["mean_paired_net_edge_bps"] == -2.0
    assert result["positive_edge_supported"] is False


def test_paired_bootstrap_rejects_degenerate_zero_variance_series():
    rows = [PairedNetOutcome(f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z", 3.0, 1.0)
            for i in range(100)]
    with pytest.raises(ValueError, match="ZERO_VARIANCE"):
        compare_against_baseline(rows, block_length=5, bootstrap_samples=1200)
