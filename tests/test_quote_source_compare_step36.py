from pathlib import Path
import pytest
from quote_source_compare_step36 import compare_quote_csvs

BASE = 1796472000000

def make_file(tmp_path: Path, name: str, rows: list[str]) -> Path:
    path = tmp_path / name
    path.write_text("symbol,timestamp,bid,ask\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path

def row(ts, bid="1.10000", ask="1.10010", symbol="EURUSD"):
    return f"{symbol},{ts},{bid},{ask}"

def test_exact_timestamp_comparison_and_audit_only(tmp_path):
    ref = make_file(tmp_path, "ref.csv", [row(BASE), row(BASE+1000, symbol="GBPUSD", bid="1.27000", ask="1.27010")])
    brk = make_file(tmp_path, "brk.csv", [row(BASE, "1.10002", "1.10012"), row(BASE+1000, "1.27001", "1.27011", "GBPUSD")])
    result = compare_quote_csvs(ref, brk)
    assert result["symbols"]["EURUSD"]["matched_rows"] == 1
    assert result["symbols"]["GBPUSD"]["matched_rows"] == 1
    assert result["symbols"]["EURUSD"]["mean_abs_mid_difference_pips"] == pytest.approx(.2)
    assert result["is_live"] is False and result["signal_eligible"] is False
    assert result["execution_enabled"] is False and result["interpolation_used"] is False

def test_reports_missing_and_extra_without_filling(tmp_path):
    ref = make_file(tmp_path, "ref.csv", [row(BASE), row(BASE+2000)])
    brk = make_file(tmp_path, "brk.csv", [row(BASE), row(BASE+1000), row(BASE+3000)])
    r = compare_quote_csvs(ref, brk)["symbols"]["EURUSD"]
    assert r["matched_rows"] == 1
    assert r["reference_unmatched_rows"] == 1
    assert r["broker_unmatched_rows"] == 2

def test_explicit_tolerance_allows_one_to_one_near_match(tmp_path):
    ref = make_file(tmp_path, "ref.csv", [row(BASE)])
    brk = make_file(tmp_path, "brk.csv", [row(BASE+500)])
    assert compare_quote_csvs(ref, brk, tolerance_ms=500)["symbols"]["EURUSD"]["matched_rows"] == 1
    assert compare_quote_csvs(ref, brk)["symbols"]["EURUSD"]["matched_rows"] == 0

def test_tolerance_is_bounded_and_explicit_integer(tmp_path):
    ref = make_file(tmp_path, "ref.csv", [row(BASE)])
    brk = make_file(tmp_path, "brk.csv", [row(BASE)])
    for value in (-1, 60001, 1.5, True):
        with pytest.raises(ValueError):
            compare_quote_csvs(ref, brk, tolerance_ms=value)

def test_no_match_has_null_metrics(tmp_path):
    ref = make_file(tmp_path, "ref.csv", [row(BASE)])
    brk = make_file(tmp_path, "brk.csv", [row(BASE+100000)])
    r = compare_quote_csvs(ref, brk)["symbols"]["EURUSD"]
    assert r["matched_rows"] == 0
    assert r["mean_abs_mid_difference_pips"] is None
    assert r["max_abs_time_difference_ms"] is None

def test_both_symbols_are_reported_even_when_absent(tmp_path):
    ref = make_file(tmp_path, "ref.csv", [row(BASE)])
    brk = make_file(tmp_path, "brk.csv", [row(BASE)])
    result = compare_quote_csvs(ref, brk)
    assert set(result["symbols"]) == {"EURUSD", "GBPUSD"}
    assert result["symbols"]["GBPUSD"]["matched_rows"] == 0
