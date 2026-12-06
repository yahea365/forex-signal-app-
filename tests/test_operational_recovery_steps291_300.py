import pytest
from app.operational_recovery import RecoveryConfig, BoundedRecoveryPolicy, readiness_decision

def test_backoff_grows_exponentially_and_caps():
    p = BoundedRecoveryPolicy(RecoveryConfig(base_delay_seconds=2, max_delay_seconds=5, multiplier=2, max_restarts=4))
    assert [p.failure()["delay_seconds"] for _ in range(4)] == [2, 4, 5, 5]

def test_restart_budget_exhaustion_is_bounded():
    p = BoundedRecoveryPolicy(RecoveryConfig(max_restarts=2))
    p.failure(); p.failure()
    assert p.failure()["reason"] == "RESTART_BUDGET_EXHAUSTED"

def test_non_transient_failure_does_not_consume_budget():
    p = BoundedRecoveryPolicy()
    result = p.failure(transient=False)
    assert result["retry"] is False and p.snapshot()["consecutive_failures"] == 0

def test_stable_period_resets_failure_count():
    p = BoundedRecoveryPolicy(RecoveryConfig(stable_period_seconds=10))
    p.failure()
    assert p.stable(9) is False
    assert p.stable(10) is True
    assert p.snapshot()["consecutive_failures"] == 0

def test_readiness_requires_every_dependency():
    assert readiness_decision(database_ok=True, storage_ok=True, provider_fresh=True)["ready"]
    for key in ("database_ok", "storage_ok", "provider_fresh"):
        flags = dict(database_ok=True, storage_ok=True, provider_fresh=True)
        flags[key] = False
        result = readiness_decision(**flags)
        assert not result["ready"] and not result["signals_allowed"]

def test_shutdown_blocks_readiness():
    r = readiness_decision(database_ok=True, storage_ok=True, provider_fresh=True, shutting_down=True)
    assert r["reasons"] == ["SHUTTING_DOWN"]

def test_multiple_failures_report_all_reasons():
    r = readiness_decision(database_ok=False, storage_ok=False, provider_fresh=False)
    assert r["reasons"] == ["DATABASE_UNAVAILABLE", "STORAGE_UNAVAILABLE", "MARKET_DATA_NOT_FRESH"]

@pytest.mark.parametrize("kwargs", [
    {"base_delay_seconds": 0}, {"max_delay_seconds": 0},
    {"multiplier": 0}, {"max_restarts": -1},
])
def test_invalid_config_rejected(kwargs):
    with pytest.raises(ValueError):
        BoundedRecoveryPolicy(RecoveryConfig(**kwargs))

def test_invalid_readiness_types_rejected():
    with pytest.raises(ValueError):
        readiness_decision(database_ok=1, storage_ok=True, provider_fresh=True)

def test_invalid_stable_duration_rejected():
    with pytest.raises(ValueError):
        BoundedRecoveryPolicy().stable(float("nan"))
