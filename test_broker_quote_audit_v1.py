import csv
from pathlib import Path

import pytest

from broker_quote_audit_v1 import QuoteAuditError, audit_quote_files, load_quote_csv


def write_csv(path: Path, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["symbol", "timestamp", "bid", "ask"])
        writer.writeheader()
        writer.writerows(rows)


def test_exact_quotes_match_and_report_is_not_readiness(tmp_path):
    broker = tmp_path / "broker.csv"
    reference = tmp_path / "reference.csv"
    rows = [
        {"symbol": "EURUSD", "timestamp": "2026-12-05T10:00:00Z", "bid": "1.08000", "ask": "1.08008"},
        {"symbol": "EURUSD", "timestamp": "2026-12-05T10:00:01Z", "bid": "1.08002", "ask": "1.08010"},
        {"symbol": "GBP/USD", "timestamp": "1796464800000", "bid": "1.27000", "ask": "1.27010"},
        {"symbol": "GBPUSD", "timestamp": "1796464801000", "bid": "1.27002", "ask": "1.27012"},
    ]
    write_csv(broker, rows)
    write_csv(reference, rows)
    report = audit_quote_files(broker, reference)
    assert report["overall_status"] == "MATCH_COVERAGE_OK_NOT_EXECUTION_VALIDATION"
    assert report["execution_or_signal_readiness"] is False
    assert report["symbols"]["EURUSD"]["matched_quotes"] == 2
    assert report["symbols"]["GBPUSD"]["broker_match_coverage"] == 1.0
    assert report["symbols"]["EURUSD"]["bid_abs_difference_pips_mean"] == 0


def test_usdjpy_quotes_use_jpy_pip_size(tmp_path):
    broker, reference = tmp_path / "jpy-b.csv", tmp_path / "jpy-r.csv"
    rows = [
        {"symbol": "USDJPY", "timestamp": "2026-12-05T10:00:00Z", "bid": "150.123", "ask": "150.133"},
        {"symbol": "USD/JPY", "timestamp": "2026-12-05T10:00:01Z", "bid": "150.124", "ask": "150.134"},
    ]
    write_csv(broker, rows)
    write_csv(reference, rows)
    report = audit_quote_files(broker, reference)
    assert report["overall_ok"] is True
    assert report["symbols"]["USDJPY"]["broker_spread_pips_p50"] == 1.0
    assert report["symbols"]["USDJPY"]["bid_abs_difference_pips_mean"] == 0.0


def test_offset_timestamp_and_nearest_matching(tmp_path):
    broker, reference = tmp_path / "b.csv", tmp_path / "r.csv"
    write_csv(broker, [{"symbol": "EURUSD", "timestamp": "2026-12-05T12:00:00+02:00", "bid": "1.1", "ask": "1.1001"},
                       {"symbol": "EURUSD", "timestamp": "2026-12-05T12:00:01+02:00", "bid": "1.1", "ask": "1.1001"}])
    write_csv(reference, [{"symbol": "EURUSD", "timestamp": "2026-12-05T10:00:00.200Z", "bid": "1.1", "ask": "1.1001"},
                          {"symbol": "EURUSD", "timestamp": "2026-12-05T10:00:01.200Z", "bid": "1.1", "ask": "1.1001"}])
    report = audit_quote_files(broker, reference, max_time_diff_ms=300)
    assert report["symbols"]["EURUSD"]["matched_quotes"] == 2
    assert report["symbols"]["EURUSD"]["timestamp_lag_reference_minus_broker_ms_median"] == 200


def test_naive_timestamp_is_rejected(tmp_path):
    path = tmp_path / "bad.csv"
    write_csv(path, [{"symbol": "EURUSD", "timestamp": "2026-12-05 10:00:00", "bid": "1.1", "ask": "1.1001"}])
    _, diag = load_quote_csv(path)
    assert diag["invalid_rows"] == 1
    assert "UTC offset" in diag["errors"][0]["reason"]


def test_crossed_and_duplicate_rows_are_flagged(tmp_path):
    path = tmp_path / "bad_quotes.csv"
    write_csv(path, [
        {"symbol": "EURUSD", "timestamp": "1796464800000", "bid": "1.1", "ask": "1.0999"},
        {"symbol": "EURUSD", "timestamp": "1796464801000", "bid": "1.1", "ask": "1.1001"},
        {"symbol": "EURUSD", "timestamp": "1796464801000", "bid": "1.1", "ask": "1.1001"},
    ])
    _, diag = load_quote_csv(path)
    assert diag["crossed_quotes"] == 1
    assert diag["duplicate_timestamps"] == 1
    assert diag["invalid_rows"] == 2


def test_low_match_coverage_requires_review(tmp_path):
    broker, reference = tmp_path / "b.csv", tmp_path / "r.csv"
    write_csv(broker, [{"symbol": "EURUSD", "timestamp": "1796464800000", "bid": "1.1", "ask": "1.1001"},
                       {"symbol": "EURUSD", "timestamp": "1796464801000", "bid": "1.1", "ask": "1.1001"}])
    write_csv(reference, [{"symbol": "EURUSD", "timestamp": "1796464900000", "bid": "1.1", "ask": "1.1001"}])
    report = audit_quote_files(broker, reference, max_time_diff_ms=50)
    assert report["symbols"]["EURUSD"]["status"] == "INSUFFICIENT_MATCHES"
    assert report["overall_status"] == "REVIEW_REQUIRED"


def test_invalid_parameters_rejected(tmp_path):
    broker, reference = tmp_path / "b.csv", tmp_path / "r.csv"
    write_csv(broker, [])
    write_csv(reference, [])
    with pytest.raises(QuoteAuditError):
        audit_quote_files(broker, reference, max_time_diff_ms=-1)
    with pytest.raises(QuoteAuditError):
        audit_quote_files(broker, reference, minimum_match_coverage=0)


def test_matching_maximizes_coverage_instead_of_consuming_nearest_quote(tmp_path):
    broker, reference = tmp_path / "b.csv", tmp_path / "r.csv"
    write_csv(broker, [
        {"symbol": "EURUSD", "timestamp": "1796464800000", "bid": "1.1", "ask": "1.1001"},
        {"symbol": "EURUSD", "timestamp": "1796464800010", "bid": "1.1", "ask": "1.1001"},
    ])
    write_csv(reference, [
        {"symbol": "EURUSD", "timestamp": "1796464799991", "bid": "1.1", "ask": "1.1001"},
        {"symbol": "EURUSD", "timestamp": "1796464800001", "bid": "1.1", "ask": "1.1001"},
    ])
    report = audit_quote_files(broker, reference, max_time_diff_ms=10)
    # Nearest-first would pair broker 10000 with reference 10001, leaving
    # broker 10010 unmatched. Maximum-cardinality matching pairs 9991 then 10001.
    eur = report["symbols"]["EURUSD"]
    assert eur["matched_quotes"] == 2
    assert eur["broker_match_coverage"] == 1.0
    assert eur["timestamp_lag_reference_minus_broker_ms_median"] == -9


def test_epoch_seconds_are_rejected_instead_of_misread_as_milliseconds(tmp_path):
    path = tmp_path / "seconds.csv"
    write_csv(path, [{"symbol": "EURUSD", "timestamp": "1796464800", "bid": "1.1", "ask": "1.1001"}])
    _, diag = load_quote_csv(path)
    assert diag["invalid_rows"] == 1
    assert "epoch milliseconds" in diag["errors"][0]["reason"]


def test_headers_are_normalized_and_malformed_rows_are_counted(tmp_path):
    path = tmp_path / "headers.csv"
    path.write_text(
        " Symbol , TIMESTAMP , Bid , Ask \n"
        "EURUSD,1796464800000,1.1,1.1001,unexpected \n"
        "EURUSD,1796464801000,1.1,1.1001\n",
        encoding="utf-8",
    )
    _, diag = load_quote_csv(path)
    assert diag["rows_seen"] == 2
    assert diag["malformed_rows"] == 1
    assert diag["rows_valid"] == 1


def test_out_of_order_source_rows_force_manual_review(tmp_path):
    broker, reference = tmp_path / "b.csv", tmp_path / "r.csv"
    write_csv(broker, [
        {"symbol": "EURUSD", "timestamp": "1796464801000", "bid": "1.1", "ask": "1.1001"},
        {"symbol": "EURUSD", "timestamp": "1796464800000", "bid": "1.1", "ask": "1.1001"},
    ])
    write_csv(reference, [
        {"symbol": "EURUSD", "timestamp": "1796464800000", "bid": "1.1", "ask": "1.1001"},
        {"symbol": "EURUSD", "timestamp": "1796464801000", "bid": "1.1", "ask": "1.1001"},
    ])
    report = audit_quote_files(broker, reference)
    assert report["broker_input"]["out_of_order_rows"] == 1
    assert report["overall_status"] == "REVIEW_REQUIRED"


def test_html_report_is_persian_mobile_friendly_and_warns_not_readiness(tmp_path):
    from broker_quote_audit_v1 import render_html_report

    broker, reference = tmp_path / "b.csv", tmp_path / "r.csv"
    rows = [
        {"symbol": "EURUSD", "timestamp": "1796464800000", "bid": "1.1", "ask": "1.1001"},
        {"symbol": "EURUSD", "timestamp": "1796464801000", "bid": "1.1001", "ask": "1.1002"},
    ]
    write_csv(broker, rows)
    write_csv(reference, rows)
    report = audit_quote_files(broker, reference)
    page = render_html_report(report)
    assert "dir=\"rtl\"" in page
    assert "viewport" in page
    assert "تأیید اجرای سفارش" in page
    assert "EURUSD" not in page  # user-facing labels are Persian
    assert "یورو / دلار آمریکا" in page


def test_html_report_escapes_untrusted_diagnostic_text():
    from broker_quote_audit_v1 import render_html_report

    report = {
        "overall_status": "REVIEW_REQUIRED",
        "execution_or_signal_readiness": False,
        "max_time_diff_ms": 1000,
        "minimum_match_coverage": 0.95,
        "symbols": {},
        "broker_input": {"errors": [{"line": 2, "reason": "<script>alert('x')</script>"}]},
        "reference_input": {"errors": []},
        "limitations": ["<img src=x onerror=alert(1)>"]
    }
    page = render_html_report(report)
    assert "<script>alert" not in page
    assert "<img src=x" not in page
    assert "&lt;script&gt;" in page
    assert "&lt;img" in page
