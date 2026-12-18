import unittest
from workspace_agent.store import ResearchStore


class DailyAuditPersistenceTests(unittest.TestCase):
    def test_daily_audit_can_be_claimed_only_once_after_completion(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            store = ResearchStore(str(Path(tmp) / "audit.sqlite3"))
            self.assertTrue(store.claim_daily_audit("2026-12-18"))
            store.complete_daily_audit("2026-12-18", 42, {"signals_audited": 8})
            self.assertFalse(store.claim_daily_audit("2026-12-18"))
            self.assertEqual(store.completed_daily_audit_days(), {"2026-12-18"})

    def test_failed_daily_audit_can_be_retried(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            store = ResearchStore(str(Path(tmp) / "audit.sqlite3"))
            self.assertTrue(store.claim_daily_audit("2026-12-18"))
            store.fail_daily_audit("2026-12-18")
            self.assertTrue(store.claim_daily_audit("2026-12-18"))


if __name__ == "__main__":
    unittest.main()
