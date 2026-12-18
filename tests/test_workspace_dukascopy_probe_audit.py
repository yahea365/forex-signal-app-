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

    def test_m1_to_m15_aggregation_requires_all_fifteen_contiguous_bars(self):
        rows=[]
        for i in range(15):
            close=1.0+i*.0001
            rows.append({"timestamp":1793664000000+i*60000,"open":close,
              "high":close+.0002,"low":close-.0002,"close":close+.00005})
        bars=MODULE.aggregate_m1_to_m15(rows)
        self.assertEqual(len(bars),1)
        self.assertEqual(bars[0]["timestamp"],1793664000000)
        self.assertAlmostEqual(bars[0]["open"],1.0)
        self.assertAlmostEqual(bars[0]["close"],1.00145)
        self.assertAlmostEqual(bars[0]["high"],1.0016)
        self.assertEqual(MODULE.aggregate_m1_to_m15(rows[:-1]),[])

    def test_m1_to_m5_aggregation_rejects_missing_minute(self):
        rows=[]
        for i in (0,1,2,4):
            close=1.0+i*.0001
            rows.append({"timestamp":1793664000000+i*60000,"open":close,
              "high":close+.0002,"low":close-.0002,"close":close+.00005})
        self.assertEqual(MODULE.aggregate_m1(rows,5),[])
        rows.insert(3,{"timestamp":1793664000000+3*60000,"open":1.0003,
          "high":1.0005,"low":1.0001,"close":1.00035})
        bars=MODULE.aggregate_m1(rows,5)
        self.assertEqual(len(bars),1)
        self.assertEqual(bars[0]["timestamp"],1793664000000)

    def test_usdjpy_without_repository_pair_is_reported_not_crashed(self):
        result=MODULE.compare_with_repository_m15("usdjpy","bid",[],.01)
        self.assertEqual(result["status"],"NO_REPOSITORY_HISTORY")
        self.assertIsNone(result["repository_file"])

    def test_percentile_uses_nearest_rank(self):
        self.assertEqual(MODULE.percentile([1,2,3,4],.95),4)
        self.assertIsNone(MODULE.percentile([],.95))

if __name__=="__main__":
    unittest.main()
