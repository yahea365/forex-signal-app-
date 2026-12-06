from pathlib import Path

import pytest

from csv_quote_ingest_step35 import (
    MAX_FILE_BYTES, QuoteCsvError, validate_quote_csv,
)


def write_csv(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "quotes.csv"
    path.write_text(text, encoding="utf-8")
    return path


def test_valid_epoch_and_iso_quotes_return_audit_only(tmp_path):
    path = write_csv(tmp_path,
        "symbol,timestamp,bid,ask\n"
        "EUR/USD,1796472000000,1.08000,1.08006\n"
        "GBPUSD,2026-12-05T11:00:00+01:00,1.27000,1.27009\n")
    result = validate_quote_csv(path)
    assert result["status"] == "VALIDATED_OFFLINE_HISTORICAL_QUOTES"
    assert result["is_live"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["row_count"] == 2
    assert result["symbol_counts"] == {"EURUSD": 1, "GBPUSD": 1}
    assert len(result["sha256"]) == 64
    assert result["first_timestamp_utc_ms"] == 1796464800000
    assert result["last_timestamp_utc_ms"] == 1796472000000


def test_utf8_bom_and_reordered_headers_supported(tmp_path):
    path = tmp_path / "bom.csv"
    path.write_bytes(b"\xef\xbb\xbfsymbol,ask,bid,timestamp\nEURUSD,1.1,1.0,1796472000000\n")
    assert validate_quote_csv(path)["row_count"] == 1


@pytest.mark.parametrize("body", [
    "symbol,timestamp,bid,ask,account\nEURUSD,1796472000000,1,1.1,x\n",
    "symbol,timestamp,bid,ask\nEURUSD,1796472000000,1.1,1.0\n",
    "symbol,timestamp,bid,ask\nEURUSD,1796472000,1.0,1.1\n",
    "symbol,timestamp,bid,ask\nEURUSD,2026-12-05T10:00:00,1.0,1.1\n",
    "symbol,timestamp,bid,ask\nEURUSD,1796472000000,nan,1.1\n",
    "symbol,timestamp,bid,ask\nEURUSD,1796472000000,1.0,inf\n",
    "symbol,timestamp,bid,ask\nUSDJPY,1796472000000,1.0,1.1\n",
])
def test_rejects_invalid_contract_rows(tmp_path, body):
    with pytest.raises(QuoteCsvError):
        validate_quote_csv(write_csv(tmp_path, body))


def test_rejects_duplicate_and_out_of_order_timestamps(tmp_path):
    duplicate = write_csv(tmp_path,
        "symbol,timestamp,bid,ask\nEURUSD,1796472000000,1,1.1\nEURUSD,1796472000000,1,1.1\n")
    with pytest.raises(QuoteCsvError, match="duplicate"):
        validate_quote_csv(duplicate)
    out_of_order = write_csv(tmp_path,
        "symbol,timestamp,bid,ask\nEURUSD,1796472001000,1,1.1\nEURUSD,1796472000000,1,1.1\n")
    with pytest.raises(QuoteCsvError, match="out-of-order"):
        validate_quote_csv(out_of_order)


def test_rejects_oversized_file_before_parsing(tmp_path):
    path = tmp_path / "large.csv"
    path.write_bytes(b"x" * (MAX_FILE_BYTES + 1))
    with pytest.raises(QuoteCsvError, match="exceeds"):
        validate_quote_csv(path)


def test_rejects_invalid_utf8_and_empty_data(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(QuoteCsvError, match="UTF-8"):
        validate_quote_csv(path)
    path.write_text("symbol,timestamp,bid,ask\n", encoding="utf-8")
    with pytest.raises(QuoteCsvError, match="no quote rows"):
        validate_quote_csv(path)


def test_blank_lines_are_ignored_and_per_symbol_order_is_independent(tmp_path):
    path = write_csv(tmp_path,
        "symbol,timestamp,bid,ask\nEURUSD,1796472000000,1,1.1\n\n"
        "GBPUSD,1796471999000,1,1.1\nEURUSD,1796472001000,1,1.1\n")
    result = validate_quote_csv(path)
    assert result["row_count"] == 3
