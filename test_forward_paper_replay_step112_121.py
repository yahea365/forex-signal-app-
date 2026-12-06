import unittest
from forward_paper_replay_step112_121 import *
FP='a'*64
class ReplayTests(unittest.TestCase):
 def setUp(self): self.e=ForwardPaperReplay(max_quote_age_ms=10000,costs=CostModel(commission_pips_round_trip=.2,slippage_pips_round_trip=.1))
 def c(self,**kw): return Candidate('x',1000,'EUR/USD','BUY',3000,FP,**kw)
 def q(self,t,b,a,i): return Quote(t,'EUR/USD',b,a,i)
 def test_future_only_equal_timestamp_excluded(self):
  r=self.e.evaluate(self.c(),[self.q(1000,1.1,1.1001,'same')]); self.assertEqual(r['reason'],'NO_POST_OBSERVATION_QUOTE')
 def test_buy_uses_ask_entry_bid_exit_and_costs(self):
  r=self.e.evaluate(self.c(),[self.q(1100,1.1,1.1001,'e'),self.q(3000,1.101,1.1011,'x')]); self.assertAlmostEqual(r['gross_pips'],9); self.assertAlmostEqual(r['net_pips'],8.7)
 def test_sell_direction(self):
  c=Candidate('s',1000,'EUR/USD','SELL',3000,FP)
  r=self.e.evaluate(c,[self.q(1100,1.1001,1.1002,'e'),self.q(3000,1.099,1.0991,'x')]); self.assertAlmostEqual(r['gross_pips'],10)
 def test_wrong_symbol_filtered(self):
  r=self.e.evaluate(self.c(),[Quote(1100,'GBP/USD',1.2,1.2001,'g')]); self.assertEqual(r['reason'],'NO_POST_OBSERVATION_QUOTE')
 def test_no_expiry_quote_unresolved(self):
  r=self.e.evaluate(self.c(),[self.q(1100,1.1,1.1001,'e'),self.q(2900,1.101,1.1011,'pre')]); self.assertEqual(r['reason'],'NO_QUOTE_AT_OR_AFTER_EXPIRY')
 def test_stale_entry_unresolved(self):
  r=ForwardPaperReplay(max_quote_age_ms=500).evaluate(self.c(),[self.q(2000,1.1,1.1001,'late'),self.q(3000,1.101,1.1011,'exit')]); self.assertEqual(r['reason'],'ENTRY_QUOTE_STALE')
 def test_wait_preserved(self):
  c=Candidate('w',1000,'EUR/USD','BUY',3000,FP,'WAIT'); r=self.e.evaluate(c,[]); self.assertEqual(r['outcome_status'],'NOT_EVALUATED')
 def test_invalid_quote_rejected(self):
  with self.assertRaises(ValueError): self.e.evaluate(self.c(),[Quote(1100,'EUR/USD',1.2,1.1,'bad')])
 def test_negative_cost_rejected(self):
  with self.assertRaises(ValueError): ForwardPaperReplay(costs=CostModel(-1,0,0))
 def test_audit_and_digest_deterministic(self):
  r=self.e.evaluate(self.c(),[self.q(1100,1.1,1.1001,'e'),self.q(3000,1.101,1.1011,'x')]); self.assertEqual(replay_digest([r]),replay_digest([r])); self.assertEqual(build_audit([r])['summary']['orders_sent'],0)
if __name__=='__main__': unittest.main()
