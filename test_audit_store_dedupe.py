import os
import tempfile
import unittest

from app import audit_store


class SignalEventDeduplicationTests(unittest.TestCase):
    def test_same_execution_candle_is_one_signal_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("FX_APP_DB_PATH")
            os.environ["FX_APP_DB_PATH"] = os.path.join(tmp, "history.sqlite3")
            try:
                def result(candle_ts, entry):
                    item = {
                        "status": "SIGNAL", "side": "BUY", "score": 80,
                        "entry": entry, "stop_loss": 1.0864,
                        "take_profits": [entry + 0.0003, entry + 0.0006, entry + 0.0009],
                        "signal_candle_ts": candle_ts,
                    }
                    return {
                        "generated_at_ms": candle_ts,
                        "summary": {"signals": 1, "waiting": 3},
                        "symbols": {"EURUSD": {"SCALP": item}},
                    }

                audit_store.record_scan(result(900_000, 1.0870), "2026-12-08T00:00:00+00:00")
                audit_store.record_scan(result(900_000, 1.0868), "2026-12-08T00:01:00+00:00")
                self.assertEqual(audit_store.get_signal_history()["count"], 1)

                audit_store.record_scan(result(1_800_000, 1.0867), "2026-12-08T00:15:00+00:00")
                self.assertEqual(audit_store.get_signal_history()["count"], 2)
            finally:
                if old is None:
                    os.environ.pop("FX_APP_DB_PATH", None)
                else:
                    os.environ["FX_APP_DB_PATH"] = old


if __name__ == "__main__":
    unittest.main()
