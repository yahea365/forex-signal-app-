import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "workspace_flat_bar_diagnostic.py"
SPEC = importlib.util.spec_from_file_location("flat_bar_diagnostic", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["timestamp", "open", "high", "low", "close"])
        writer.writerows(rows)

class FlatBarDiagnosticTests(unittest.TestCase):
    def test_paired_flat_and_side_only_bars_are_separated(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bid = root / "bid.csv"
            ask = root / "ask.csv"
            out = root / "report.json"
            # UTC 00:00 and 00:15 both flat on both sides; 00:30 bid-only flat.
            write_csv(bid, [
                [1733011200000, 1.0, 1.0, 1.0, 1.0],
                [1733012100000, 1.0, 1.0, 1.0, 1.0],
                [1733013000000, 1.0, 1.0, 1.0, 1.0],
            ])
            write_csv(ask, [
                [1733011200000, 1.1, 1.1, 1.1, 1.1],
                [1733012100000, 1.1, 1.1, 1.1, 1.1],
                [1733013000000, 1.1, 1.11, 1.09, 1.1],
            ])
            MODULE.HISTORY = root
            MODULE.OUT = out
            MODULE.SOURCES = {"TEST": ("bid.csv", "ask.csv")}
            MODULE.run()
            result = json.loads(out.read_text())["symbols"]["TEST"]
            self.assertEqual(result["matched_timestamps"], 3)
            self.assertEqual(result["both_sides_flat_count"], 2)
            self.assertEqual(result["bid_only_flat_count"], 1)
            self.assertEqual(result["ask_only_flat_count"], 0)
            self.assertEqual(result["max_consecutive_both_flat_m15"], 2)
            self.assertEqual(result["both_flat_utc_hour_counts"], {"0": 2})
            self.assertEqual(result["weekend_both_flat_count"],2)
            self.assertEqual(result["weekend_share_of_both_flat"],1.0)
            self.assertEqual(result["utc_weekday_flat_rates"]["Sunday"]["both_flat_ratio"],2/3)
            self.assertEqual(result["status"], "DIAGNOSTIC_ONLY")

    def test_flat_streak_breaks_across_missing_m15_interval(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);bid=root/"bid.csv";ask=root/"ask.csv";out=root/"report.json"
            write_csv(bid,[[1733011200000,1,1,1,1],[1733013000000,1,1,1,1]])
            write_csv(ask,[[1733011200000,1.1,1.1,1.1,1.1],[1733013000000,1.1,1.1,1.1,1.1]])
            MODULE.HISTORY=root;MODULE.OUT=out;MODULE.SOURCES={"TEST":("bid.csv","ask.csv")}
            MODULE.run()
            result=json.loads(out.read_text())["symbols"]["TEST"]
            self.assertEqual(result["max_consecutive_both_flat_m15"],1)

    def test_sunday_flat_concentration_is_separated_from_weekday_maintenance(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);bid=root/"bid.csv";ask=root/"ask.csv";out=root/"report.json"
            bid_rows=[];ask_rows=[]
            sunday=1733011200000
            for i in range(10):
                ts=sunday+i*900000
                if i<9:
                    bid_rows.append([ts,1,1,1,1]);ask_rows.append([ts,1.1,1.1,1.1,1.1])
                else:
                    bid_rows.append([ts,1,1.01,.99,1.005]);ask_rows.append([ts,1.1,1.11,1.09,1.105])
            monday=sunday+86400000
            for i in range(5):
                ts=monday+i*900000
                bid_rows.append([ts,1,1.01,.99,1.005]);ask_rows.append([ts,1.1,1.11,1.09,1.105])
            write_csv(bid,bid_rows);write_csv(ask,ask_rows)
            MODULE.HISTORY=root;MODULE.OUT=out;MODULE.SOURCES={"TEST":("bid.csv","ask.csv")}
            MODULE.run()
            result=json.loads(out.read_text())["symbols"]["TEST"]
            self.assertEqual(result["sunday_both_flat_ratio"],.9)
            self.assertEqual(result["weekday_only_both_flat_ratio"],0)
            self.assertIn("LIKELY_SUNDAY_MARKET_CLOSURE",result["flat_source_classification"])

    def test_missing_source_is_reported_not_silently_skipped(self):
        with tempfile.TemporaryDirectory() as temp:
            MODULE.HISTORY = Path(temp)
            MODULE.OUT = Path(temp) / "report.json"
            MODULE.SOURCES = {"TEST": ("absent_bid.csv", "absent_ask.csv")}
            MODULE.run()
            result = json.loads(MODULE.OUT.read_text())["symbols"]["TEST"]
            self.assertEqual(result["status"], "MISSING_SOURCE")

if __name__ == "__main__":
    unittest.main()
