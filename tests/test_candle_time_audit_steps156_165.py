import unittest
import tempfile
from pathlib import Path
from candle_time_audit_steps156_165 import (infer_cadence,audit_time_semantics,audit_gaps,
    aggregate_ohlc,compare_aggregated,snapshot_contract,freshness_gate,load_bars_prefix)


def m15(n=8):
    rows=[]
    for i in range(n):
        p=1.1+i*0.0001
        rows.append({'timestamp':1700000100000+i*900000,'open':p,'high':p+0.0002,'low':p-0.0001,'close':p+0.0001})
    return rows

class CandleTimeAuditTests(unittest.TestCase):
    def test_156_epoch_ms_and_timeframe_cadence(self):
        r=audit_time_semantics(m15(4),'M15')
        self.assertEqual(r['timestamp_unit'],'UNIX_EPOCH_MILLISECONDS_CANDIDATE')
        self.assertEqual(r['observed_median_interval_ms'],900000)
        self.assertEqual(r['bar_label_convention'],'NOT_VERIFIED_PROVIDER_METADATA_ABSENT')
    def test_157_duplicate_or_reordered_timestamp_wait(self):
        rows=m15(3); rows[2]=dict(rows[1])
        self.assertEqual(infer_cadence(rows)['status'],'WAIT')
    def test_158_gap_detection_does_not_invent_session_calendar(self):
        rows=m15(3); rows[2]['timestamp']+=3600000
        r=audit_gaps(rows,'M15')
        self.assertGreaterEqual(r['gap_count'],1)
        self.assertEqual(r['session_calendar'],'NOT_VERIFIED_NO_PROVIDER_CALENDAR')
    def test_159_aggregate_only_complete_h1_buckets(self):
        rows=m15(4); rows=[dict(x,timestamp=1699999200000+i*900000) for i,x in enumerate(rows)]
        out=aggregate_ohlc(rows,'H1')
        self.assertEqual(len(out),1)
        self.assertEqual(out[0]['high'],max(x['high'] for x in rows))
    def test_160_incomplete_bucket_is_not_aggregated(self):
        self.assertEqual(aggregate_ohlc(m15(3),'H1'),[])
    def test_161_compare_exact_aggregated_h1(self):
        rows=[dict(x,timestamp=1699999200000+i*900000) for i,x in enumerate(m15(4))]
        agg=aggregate_ohlc(rows,'H1')
        r=compare_aggregated(rows,agg,'H1')
        self.assertEqual(r['status'],'PASS')
    def test_162_snapshot_missing_fields_wait(self):
        self.assertEqual(snapshot_contract({'symbol':'EUR/USD'})['status'],'WAIT')
    def test_163_snapshot_rejects_non_authenticated(self):
        s={'symbol':'EUR/USD','timestamp_ms':1,'timeframe':'M15','price':1.1,'data_status':'HISTORICAL'}
        self.assertEqual(snapshot_contract(s)['status'],'WAIT')
    def test_164_freshness_stale_or_future_wait(self):
        self.assertEqual(freshness_gate(timestamp_ms=100,now_ms=1000,max_age_ms=10,authenticated=True,complete=True)['status'],'WAIT')
        self.assertEqual(freshness_gate(timestamp_ms=1100,now_ms=1000,max_age_ms=10,authenticated=True,complete=True)['status'],'WAIT')
    def test_165_execution_invariant_always_off(self):
        r=freshness_gate(timestamp_ms=1000,now_ms=1000,max_age_ms=10,authenticated=True,complete=True)
        self.assertFalse(r['execution_enabled']); self.assertEqual(r['orders_sent'],0)
    def test_165_prefix_loader_excludes_final_twenty_percent(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'x.csv'
            p.write_text('timestamp,open,high,low,close\n'+''.join(f'{1700000000000+i*900000},1,1.1,0.9,1\n' for i in range(10)))
            rows,digest,total,selected=load_bars_prefix(p,0.8)
            self.assertEqual((len(rows),total,selected),(8,10,8))
            self.assertEqual(len(digest),64)

if __name__=='__main__': unittest.main()
