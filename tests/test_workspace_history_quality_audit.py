import tempfile, unittest
from pathlib import Path
from scripts.workspace_history_quality_audit import audit_file
class RawHistoryAuditTests(unittest.TestCase):
 def make_csv(self, rows):
  f=tempfile.NamedTemporaryFile(mode="w",delete=False,encoding="utf-8",newline="")
  f.write("timestamp,open,high,low,close\\n")
  for row in rows:f.write(",".join(map(str,row))+"\\n")
  f.close();return Path(f.name)
 def test_flat_bars_are_reported_and_not_mutated(self):
  p=self.make_csv([[900000*(i+1),1,1,1,1] for i in range(8)])
  r=audit_file(p,.0001);self.assertEqual(r["flat_rows"],8);self.assertEqual(r["max_consecutive_flat_m15"],8);self.assertEqual(r["status"],"REVIEW_REQUIRED");p.unlink()
 def test_duplicate_and_invalid_ohlc_detected(self):
  p=self.make_csv([[900000,1,1,1,1],[900000,1,0,2,1]])
  r=audit_file(p,.0001);self.assertEqual(r["duplicate_timestamps"],1);self.assertEqual(r["invalid_ohlc_rows"],1);p.unlink()
 def test_malformed_row_counted(self):
  p=self.make_csv([["bad",1,1,1,1],[900000,1,2,.5,1]])
  r=audit_file(p,.0001);self.assertEqual(r["malformed_rows"],1);p.unlink()
if __name__=="__main__":unittest.main()
