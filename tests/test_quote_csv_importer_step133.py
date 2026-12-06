import csv
from pathlib import Path
from quote_csv_importer_step133 import import_quote_csv

HEADER = ["symbol", "source_timestamp", "received_timestamp", "bid", "ask", "provider"]

def write(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w=csv.writer(f); w.writerow(HEADER); w.writerows(rows)

def test_accept_and_quarantine_rows(tmp_path):
    p=tmp_path/"quotes.csv"
    write(p, [
        ["EURUSD", "2026-12-05T10:00:00Z", "2026-12-05T10:00:01Z", "1.1", "1.1001", "DemoFeed",],
        ["GBPUSD", "2026-12-05T10:00:00+00:00", "2026-12-05T10:00:02+00:00", "1.25", "1.249", "DemoFeed"],
        ["EURUSD", "2026-12-05T10:00:00Z", "2026-12-05T10:00:03Z", "1.1", "1.1001", "DemoFeed"],
        ["EURUSD", "2026-12-05T10:01:00", "2026-12-05T10:01:01Z", "1.1", "1.1002", "DemoFeed"],
    ])
    out=import_quote_csv(p)
    assert out["rows_accepted"] == 1
    assert out["rows_quarantined"] == 3
    assert out["accepted"][0]["signal_eligible"] is False
    assert out["quarantine"][0]["reason"] == "ask_below_bid"
    assert out["quarantine"][1]["reason"] == "duplicate_timestamp"
    assert out["quarantine"][2]["reason"] == "timezone_required"

def test_receive_before_source_quarantined(tmp_path):
    p=tmp_path/"quotes.csv"
    write(p, [["EUR/USD", "2026-12-05T10:00:00Z", "2026-12-05T09:59:59Z", "1.1", "1.1001", "Feed"]])
    out=import_quote_csv(p)
    assert out["rows_accepted"] == 0
    assert out["quarantine"][0]["reason"] == "received_before_source"
