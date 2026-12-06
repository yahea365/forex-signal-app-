import pytest
from quote_quality_gate_step37 import QualityThresholds, evaluate_quote_quality


def report(**overrides):
    symbol = {
        "reference_rows": 200, "broker_rows": 200, "matched_rows": 200,
        "reference_unmatched_rows": 0, "broker_unmatched_rows": 0,
        "mean_abs_mid_difference_pips": 0.1,
        "max_abs_mid_difference_pips": 0.3,
        "mean_abs_spread_difference_pips": 0.1,
        "max_abs_time_difference_ms": 100,
    }
    symbol.update(overrides)
    return {"is_live": False, "execution_enabled": False,
            "signal_eligible": False, "symbols": {"EURUSD": symbol}}


def test_good_historical_data_passes_but_never_signal_eligible():
    result = evaluate_quote_quality(report())
    assert result["status"] == "PASS"
    assert result["analysis_eligible"] is True
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_low_coverage_rejects():
    result = evaluate_quote_quality(report(reference_rows=200, matched_rows=180))
    assert result["status"] == "REJECT_WAIT"
    assert "REFERENCE_COVERAGE_BELOW_MINIMUM" in result["symbols"]["EURUSD"]["reasons"]


def test_too_few_quotes_rejects():
    result = evaluate_quote_quality(report(reference_rows=20, broker_rows=20, matched_rows=20))
    assert result["status"] == "REJECT_WAIT"


def test_price_or_spread_deviation_rejects():
    result = evaluate_quote_quality(report(max_abs_mid_difference_pips=2.0))
    assert result["status"] == "REJECT_WAIT"
    assert "PEAK_MID_DIFFERENCE_TOO_HIGH" in result["symbols"]["EURUSD"]["reasons"]


def test_source_time_skew_rejects():
    assert evaluate_quote_quality(report(max_abs_time_difference_ms=5000))["status"] == "REJECT_WAIT"


def test_near_limit_warns():
    result = evaluate_quote_quality(report(mean_abs_mid_difference_pips=0.42))
    assert result["status"] == "WARNING"


def test_missing_metrics_reject_instead_of_guessing():
    result = evaluate_quote_quality(report(mean_abs_mid_difference_pips=None))
    assert result["status"] == "REJECT_WAIT"
    assert "COMPARISON_METRICS_UNAVAILABLE" in result["symbols"]["EURUSD"]["reasons"]


def test_invalid_thresholds_rejected():
    with pytest.raises(ValueError):
        evaluate_quote_quality(report(), thresholds=QualityThresholds(min_reference_coverage=1.5))


def test_non_offline_report_rejected():
    r = report()
    r["is_live"] = True
    with pytest.raises(ValueError):
        evaluate_quote_quality(r)


def test_no_freshness_claim_without_explicit_clock():
    result = evaluate_quote_quality(report())
    assert result["freshness_assessed"] is False
    assert result["symbols"]["EURUSD"]["reference_age_ms"] is None
