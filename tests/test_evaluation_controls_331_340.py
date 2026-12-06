from datetime import datetime, timezone, timedelta
import pytest
from app.evaluation_controls_331_340 import (
    CostModel, net_result_pips, validate_oos_windows,
    evaluate_trade_sample, ForwardPaperLedger,
)

def test_cost_model_requires_verified_and_accounts_all_costs():
    unverified = CostModel(0.8, 0.1, 0.4, 0.2, False)
    with pytest.raises(ValueError, match="COSTS_UNVERIFIED"):
        net_result_pips(3, unverified)
    verified = CostModel(0.8, 0.1, 0.4, 0.2, True)
    assert net_result_pips(3, verified) == 1.4

def test_negative_or_nonfinite_costs_block():
    assert CostModel(-1, 0, 0, verified=True).validate()[0] is False
    assert CostModel(float("nan"), 0, 0, verified=True).validate()[0] is False

def test_oos_windows_are_utc_and_non_overlapping():
    d = datetime(2026, 1, 1, tzinfo=timezone.utc)
    day = timedelta(days=1)
    assert validate_oos_windows((d,d+day),(d+2*day,d+3*day),(d+4*day,d+5*day))[0]
    assert validate_oos_windows((d,d+2*day),(d+day,d+3*day),(d+4*day,d+5*day))[1] == "WINDOW_OVERLAP_OR_LEAKAGE"
    naive = datetime(2026,1,1)
    assert validate_oos_windows((naive,naive+day),(d+2*day,d+3*day),(d+4*day,d+5*day))[1] == "TIMEZONE_REQUIRED"

def test_oos_rejects_non_utc():
    tz = timezone(timedelta(hours=2))
    d = datetime(2026,1,1,tzinfo=tz)
    assert validate_oos_windows((d,d+timedelta(days=1)),(d+timedelta(days=2),d+timedelta(days=3)),(d+timedelta(days=4),d+timedelta(days=5)))[1] == "UTC_REQUIRED"

def test_sample_requires_minimum_and_verified_costs():
    rows = [{"gross_pips": 2.0} for _ in range(30)]
    assert evaluate_trade_sample(rows, CostModel(1,0,0,verified=False))["status"] == "BLOCKED"
    result = evaluate_trade_sample(rows, CostModel(1,0,0,verified=True))
    assert result["status"] == "EVALUATED"
    assert result["net_total_pips"] == 30
    assert result["execution_enabled"] is False

def test_forward_paper_ledger_is_append_only_and_never_orders():
    ledger = ForwardPaperLedger()
    d = datetime(2026,1,1,tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="UNVERIFIED_SOURCE"):
        ledger.record(signal_id="x",symbol="EURUSD",side="BUY",observed_at=d,source_verified=False)
    ledger.record(signal_id="x",symbol="EURUSD",side="BUY",observed_at=d,source_verified=True)
    with pytest.raises(ValueError, match="NON_MONOTONIC"):
        ledger.record(signal_id="y",symbol="GBPUSD",side="SELL",observed_at=d,source_verified=True)
    assert ledger.order_count == 0
    assert ledger.snapshot()[0]["order_sent"] is False

def test_invalid_trade_sample_is_blocked():
    rows = [{"gross_pips": float("inf")}] * 30
    result = evaluate_trade_sample(rows, CostModel(0.5,0,0,verified=True))
    assert result["status"] == "BLOCKED"
