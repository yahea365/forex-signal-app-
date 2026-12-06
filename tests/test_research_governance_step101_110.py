import pytest
from research_governance_step101_110 import (
    ChronologicalSplit, CandidateManifest, bootstrap_mean_interval,
    evaluate_validation_candidate, ForwardPaperLedger,
)


def manifest():
    return CandidateManifest("trend-pullback", "0.1.0", "abc123", {"risk": 0.5, "lookback": 20})


def test_split_classifies_locked_test_without_exposing_values():
    split = ChronologicalSplit(0, 10, 10, 20, 20, 30)
    assert split.classify(5) == "TRAIN"
    assert split.classify(15) == "VALIDATION"
    assert split.classify(25) == "LOCKED_TEST"
    assert split.classify(30) == "OUTSIDE"


def test_split_rejects_overlap():
    with pytest.raises(ValueError):
        ChronologicalSplit(0, 11, 10, 20, 20, 30)


def test_candidate_fingerprint_is_deterministic():
    assert manifest().fingerprint() == manifest().fingerprint()


def test_bootstrap_interval_is_deterministic():
    a = bootstrap_mean_interval([1.0, 2.0, -1.0, 3.0], iterations=300)
    b = bootstrap_mean_interval([1.0, 2.0, -1.0, 3.0], iterations=300)
    assert a == b


def test_validation_gate_never_approves_live():
    folds = [{"start_ms": i * 10, "end_ms": (i + 1) * 10,
              "net_returns": [2.0, 1.0, 2.0, 1.0]} for i in range(4)]
    flat = [x for f in folds for x in f["net_returns"]]
    out = evaluate_validation_candidate(manifest=manifest(), folds=folds,
        cost_stress={0.5: [x - 0.5 for x in flat]}, min_trades=10)
    assert out["status"] == "VALIDATION_CANDIDATE"
    assert out["locked_test_accessed"] is False
    assert out["signal_eligible"] is False
    assert out["execution_enabled"] is False


def test_validation_gate_rejects_missing_cost_scenario():
    folds = [{"start_ms": i * 10, "end_ms": (i + 1) * 10, "net_returns": [1.0]} for i in range(4)]
    with pytest.raises(ValueError):
        evaluate_validation_candidate(manifest=manifest(), folds=folds, cost_stress={})


def test_validation_folds_must_be_disjoint_and_chronological():
    folds = [{"start_ms": 0, "end_ms": 20, "net_returns": [1.0]},
             {"start_ms": 10, "end_ms": 30, "net_returns": [1.0]},
             {"start_ms": 30, "end_ms": 40, "net_returns": [1.0]},
             {"start_ms": 40, "end_ms": 50, "net_returns": [1.0]}]
    with pytest.raises(ValueError):
        evaluate_validation_candidate(manifest=manifest(), folds=folds, cost_stress={0.5: [0.5] * 4})


def test_paper_ledger_rejects_duplicate_and_out_of_order():
    ledger = ForwardPaperLedger()
    ledger.record(observation_id="a", timestamp_ms=100, symbol="EUR/USD", status="WAIT", candidate_fingerprint="hash")
    with pytest.raises(ValueError):
        ledger.record(observation_id="a", timestamp_ms=101, symbol="EUR/USD", status="WAIT", candidate_fingerprint="hash")
    with pytest.raises(ValueError):
        ledger.record(observation_id="b", timestamp_ms=99, symbol="EUR/USD", status="WAIT", candidate_fingerprint="hash")
    assert ledger.snapshot()["orders_sent"] == 0


def test_paper_ledger_records_no_execution():
    ledger = ForwardPaperLedger()
    ledger.record(observation_id="x", timestamp_ms=1, symbol="GBP/USD", status="CANDIDATE", candidate_fingerprint="f")
    assert ledger.snapshot()["count"] == 1
    assert ledger.snapshot()["execution_enabled"] is False
