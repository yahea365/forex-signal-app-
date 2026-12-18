import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT=Path(__file__).resolve().parents[1]/"scripts"/"workspace_dukascopy_probe_audit.py"
SPEC=importlib.util.spec_from_file_location("dukascopy_probe",SCRIPT)
MODULE=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(MODULE)

class DukascopyProbeAuditTests(unittest.TestCase):
    def write_csv(self,folder,rows):
        path=Path(folder)/"sample.csv"
        path.write_text("timestamp,open,high,low,close,volume\n"+rows,encoding="utf-8")
        return path

    def test_valid_bid_ask_sample_counts_flats_volumes_and_gaps(self):
        with tempfile.TemporaryDirectory() as folder:
            path=self.write_csv(folder,
                "1793664000000,1.1,1.1,1.1,1.1,0\n"
                "1793664060000,1.1,1.2,1.0,1.15,10\n"
                "1793664180000,1.15,1.2,1.1,1.18,5\n")
            rows,audit=MODULE.load(path)
            self.assertEqual(len(rows),3)
            self.assertEqual(audit["flat_rows"],1)
            self.assertEqual(audit["zero_volume_rows"],1)
            self.assertEqual(audit["non_one_minute_intervals"],1)
            self.assertEqual(audit["status"],"PASS_SAMPLE_PARSE")
            self.assertEqual(len(audit["sha256"]),64)

    def test_duplicate_timestamps_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path=self.write_csv(folder,
                "1793664000000,1.1,1.2,1.0,1.15,1\n"
                "1793664000000,1.1,1.2,1.0,1.15,1\n")
            _,audit=MODULE.load(path)
            self.assertEqual(audit["duplicate_timestamps"],1)
            self.assertEqual(audit["status"],"REVIEW_REQUIRED")

    def test_invalid_ohlc_row_is_counted_as_malformed(self):
        with tempfile.TemporaryDirectory() as folder:
            path=self.write_csv(folder,"1793664000000,1.1,1.0,1.2,1.15,1\n")
            _,audit=MODULE.load(path)
            self.assertEqual(audit["malformed_rows"],1)
            self.assertEqual(audit["status"],"REVIEW_REQUIRED")

    def test_percentile_uses_nearest_rank(self):
        self.assertEqual(MODULE.percentile([1,2,3,4],.95),4)
        self.assertIsNone(MODULE.percentile([],.95))

if __name__=="__main__":
    unittest.main()
