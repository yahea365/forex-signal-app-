import json, tempfile, unittest
from pathlib import Path
from paper_governance_steps122_132 import *
FP='a'*64
class GovernanceTests(unittest.TestCase):
 def setUp(self): self.tmp=tempfile.TemporaryDirectory(); self.p=Path(self.tmp.name)
 def tearDown(self): self.tmp.cleanup()
 def decision(self,**kw):
  x=dict(decision_id='d1',observed_at_ms=1000,symbol='EUR/USD',status='CANDIDATE',side='BUY',horizon='SCALP_M5',expiry_at_ms=2000,snapshot_fingerprint=FP,context={'regime':'trend'}); x.update(kw); return PaperDecision(**x)
 def test_122_versioned_decision_schema_roundtrip(self):
  l=DecisionLedger(self.p/'d.jsonl'); l.append_decision(self.decision()); self.assertEqual(l.decisions()[0].horizon,'SCALP_M5')
 def test_122_unknown_schema_rejected(self):
  with self.assertRaises(ValueError): self.decision(schema_version=2).validate()
 def test_122_candidate_requires_side(self):
  with self.assertRaises(ValueError): self.decision(side=None).validate()
 def test_122_invalid_context_nan_rejected(self):
  with self.assertRaises(ValueError): self.decision(context={'x':float('nan')}).validate()
 def test_122_expiry_after_observation(self):
  with self.assertRaises(ValueError): self.decision(expiry_at_ms=1000).validate()
 def test_123_quote_ledger_append_verify(self):
  l=QuoteLedger(self.p/'q.jsonl'); q=QuoteRecord('q1','EUR/USD','feed-A',1000,1010,1,1.1,1.1001); l.append_quote(q); self.assertEqual(l.quotes(),[q])
 def test_123_sequence_gap_rejected(self):
  l=QuoteLedger(self.p/'q');
  with self.assertRaises(ValueError): l.append_quote(QuoteRecord('q2','EUR/USD','x',1000,1000,2,1.1,1.2))
 def test_123_receipt_before_source_rejected(self):
  with self.assertRaises(ValueError): QuoteRecord('q','EUR/USD','x',1001,1000,1,1.1,1.2).validate()
 def test_123_crossed_quote_rejected(self):
  with self.assertRaises(ValueError): QuoteRecord('q','EUR/USD','x',1000,1000,1,1.2,1.1).validate()
 def test_124_provider_label_not_authentication(self):
  q=QuoteRecord('q','EUR/USD','provider-name',1000,1000,1,1.1,1.2); q.validate(); self.assertEqual(coverage_report([q],[],now_ms=1000)['coverage_status'],'DATA_PRESENT_NOT_AUTHENTICATED')
 def test_125_missing_costs_block_readiness(self):
  r=runtime_readiness(quotes_authenticated=True,broker_costs_configured=False,forward_paper_observations=5); self.assertIn('BROKER_COSTS_NOT_CONFIGURED',r['blockers'])
 def test_126_coverage_counts_stale(self):
  qs=[QuoteRecord('q1','EUR/USD','x',1000,1000,1,1.1,1.2),QuoteRecord('q2','GBP/USD','y',1000,90000,2,1.1,1.2)]
  r=coverage_report(qs,[self.decision(),self.decision(decision_id='w',status='WAIT',side=None)],now_ms=100000,max_age_ms=30000); self.assertEqual(r['fresh_quote_count'],1); self.assertEqual(r['wait_count'],1)
 def test_127_no_order_claim(self):
  r=coverage_report([],[],now_ms=1000); self.assertEqual(r['orders_sent'],0); self.assertFalse(r['execution_enabled'])
 def test_128_split_manifest_disjoint(self):
  m=research_manifest('ds',['a','b'],['c'],['z']); self.assertEqual(m['locked_test_usage'],'FINAL_REPORT_ONLY_NO_TUNING')
 def test_128_split_overlap_rejected(self):
  with self.assertRaises(ValueError): research_manifest('ds',['a'],['a'])
 def test_129_manifest_repeatable(self):
  a=research_manifest('ds',['b','a'],['c']); b=research_manifest('ds',['a','b'],['c']); self.assertEqual(a['manifest_sha256'],b['manifest_sha256'])
 def test_130_audit_export_digest(self):
  p=self.p/'audit.json'; r={'count':2}; h=export_audit_json(r,p); self.assertEqual(json.loads(p.read_text())['orders_sent'],0); self.assertEqual(len(h),64)
 def test_131_readiness_requires_all_gates(self):
  r=runtime_readiness(quotes_authenticated=True,broker_costs_configured=True,forward_paper_observations=1,strategy_approved=True); self.assertEqual(r['status'],'READY_FOR_REVIEW')
 def test_131_no_strategy_approval_default(self):
  r=runtime_readiness(quotes_authenticated=True,broker_costs_configured=True,forward_paper_observations=100); self.assertEqual(r['status'],'RESEARCH_HOLD')
 def test_132_hash_chain_detects_tamper(self):
  p=self.p/'d'; l=DecisionLedger(p); l.append_decision(self.decision()); data=json.loads(p.read_text()); data['payload']['side']='SELL'; p.write_text(json.dumps(data)+'\n')
  with self.assertRaises(ValueError): DecisionLedger(p)
 def test_132_duplicate_decision_rejected(self):
  l=DecisionLedger(self.p/'d'); l.append_decision(self.decision())
  with self.assertRaises(ValueError): l.append_decision(self.decision())
if __name__=='__main__': unittest.main()
