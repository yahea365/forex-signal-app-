import math
import tempfile
import unittest
from pathlib import Path

from support_resistance_audit_steps146_155 import (
    validate_ohlc, audit_chronological, pivot_confirmation_audit,
    read_ohlc_csv, audit_file, audit_timeframe_alignment,
    context_snapshot_gate, summarize_prefix_stability,
)
from market_context_v1 import _pivots, market_structure


def bars(n=260):
    out = []
    for i in range(n):
        c = 1.10 + 0.00015 * math.sin(i / 5) + i * 0.000001
        out.append({"timestamp": 1_700_000_000_000 + i * 900_000,
                    "open": c, "high": c + 0.00008, "low": c - 0.00008, "close": c})
    return out


class SupportResistanceAuditTests(unittest.TestCase):
    def test_146_ohlc_validation_rejects_bad_bounds_and_duplicates(self):
        source = bars(3)
        source[1] = dict(source[1], high=0.5)
        source.append(dict(source[0]))
        valid, rejected = validate_ohlc(source)
        self.assertEqual(len(valid), 2)
        self.assertEqual(rejected["invalid_ohlc_bounds"], 1)
        self.assertEqual(rejected["duplicate_timestamp"], 1)

    def test_146_nonfinite_ohlc_is_rejected(self):
        source = bars(1)
        source[0]["close"] = float("nan")
        valid, rejected = validate_ohlc(source)
        self.assertFalse(valid)
        self.assertEqual(rejected["invalid_ohlc"], 1)

    def test_147_pivots_are_not_available_before_right_bars(self):
        source = bars(90)
        audit = pivot_confirmation_audit(source)
        self.assertTrue(audit["all_confirmations_causal"])
        self.assertTrue(all(x["available_from_index"] >= x["pivot_index"] + 3 for x in audit["confirmations"]))

    def test_147_prefix_cannot_confirm_pivot_until_right_side_exists(self):
        source = bars(80)
        highs, lows = _pivots(source[:30], right=3)
        self.assertTrue(all(i + 3 < 30 for i, _ in highs + lows))

    def test_148_zone_output_is_deterministic_for_same_prefix(self):
        source = bars(180)
        a = market_structure(source[:150])
        b = market_structure(source[:150])
        self.assertEqual(a["support_zones"], b["support_zones"])
        self.assertEqual(a["resistance_zones"], b["resistance_zones"])

    def test_149_chronological_audit_never_evaluates_final_holdout(self):
        result = audit_chronological(bars(300), stride=3)
        ranges = result["chronological_ranges"]
        self.assertFalse(ranges["holdout_evaluated"])
        self.assertFalse(result["locked_test_accessed"])
        self.assertEqual(result["orders_sent"], 0)
        self.assertGreater(result["metrics"]["train"]["snapshots"], 0)
        self.assertGreater(result["metrics"]["validation"]["snapshots"], 0)

    def test_150_insufficient_history_produces_no_snapshots(self):
        result = audit_chronological(bars(15))
        self.assertEqual(result["snapshots_evaluated"], 0)

    def test_150_future_rows_do_not_change_prior_snapshot(self):
        source = bars(200)
        before = market_structure(source[:150])
        _ = market_structure(source)
        after = market_structure(source[:150])
        self.assertEqual(before, after)

    def test_csv_reader_hashes_exact_input(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sample.csv"
            path.write_text("timestamp,open,high,low,close\n1700000000000,1,1.1,0.9,1.02\n")
            rows, rejected, digest = read_ohlc_csv(path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(len(digest), 64)
            self.assertFalse(any(rejected.values()))

    def test_audit_file_marks_offline_research_only(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "tiny.csv"
            path.write_text("timestamp,open,high,low,close\n" + "".join(
                f"{1700000000000+i*900000},1,1.0001,0.9999,1\n" for i in range(40)))
            result = audit_file(path, stride=2)
            self.assertEqual(result["status"], "OFFLINE_RESEARCH_ONLY")
            self.assertEqual(result["execution_enabled"], False)

    def test_151_invalid_split_is_rejected(self):
        with self.assertRaises(ValueError):
            audit_chronological(bars(100), train_fraction=0.8, validation_fraction=0.3)

    def test_149_higher_timeframe_alignment_never_uses_future_bar(self):
        lower = [{"timestamp": 100}, {"timestamp": 200}, {"timestamp": 300}]
        higher = [{"timestamp": 150}, {"timestamp": 250}]
        result = audit_timeframe_alignment(lower, higher, max_age_ms=100)
        self.assertEqual(result["future_timestamp_matches"], 0)
        self.assertEqual(result["future_or_missing"], 1)
        self.assertEqual(result["status"], "WAIT")

    def test_150_context_gate_fails_closed(self):
        result = context_snapshot_gate(quote_fresh=True, quote_authenticated=False,
            ohlc_fresh=True, timeframe_aligned=True, context_verified=True)
        self.assertEqual(result["status"], "WAIT")
        self.assertFalse(result["signal_authorized"])
        self.assertEqual(result["orders_sent"], 0)

    def test_151_prefix_stability_is_descriptive_not_optimization(self):
        result = summarize_prefix_stability(bars(240), endpoints=[100, 150, 200])
        self.assertEqual(len(result["records"]), 3)
        self.assertFalse(result["parameter_selection_performed"])
        self.assertFalse(result["locked_test_accessed"])

    def test_155_no_claim_of_strategy_validation(self):
        result = audit_chronological(bars(100))
        self.assertEqual(result["status"], "OFFLINE_RESEARCH_ONLY")
        self.assertFalse(result["locked_test_accessed"])


if __name__ == "__main__":
    unittest.main()
