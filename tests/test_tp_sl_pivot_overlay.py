import unittest

from app.quant_lab.tp_sl_pivot_overlay import calculate_levels


def candles(n=100, start=1.1000):
    out = []
    for i in range(n):
        change = 0.00018 if i % 9 < 5 else -0.00014
        close = start + change
        op = start
        out.append({
            "ts": i * 900000,
            "open": op,
            "high": max(op, close) + 0.00010,
            "low": min(op, close) - 0.00010,
            "close": close,
        })
        start = close
    return out


class PivotOverlayTests(unittest.TestCase):
    def signal(self, side="BUY"):
        return {
            "status": "SIGNAL", "side": side, "entry": 1.1000,
            "stop_loss": 1.0994, "take_profits": [1.1006, 1.1012, 1.1018],
            "signal_id": "stable-id",
        }

    def test_only_levels_change_and_signal_identity_is_preserved(self):
        original = self.signal()
        result = calculate_levels(original, candles(), symbol="EURUSD")
        self.assertEqual(result["status"], original["status"])
        self.assertEqual(result["side"], original["side"])
        self.assertEqual(result["entry"], original["entry"])
        self.assertEqual(result["signal_id"], original["signal_id"])
        self.assertEqual(result["tp_sl_overlay"]["status"], "APPLIED")
        self.assertNotEqual(result["stop_loss"], original["stop_loss"])

    def test_active_adapter_schema_uses_direction_without_status_field(self):
        original = {
            "direction": "BUY", "entry": 1.1000,
            "stop_loss": 1.0994, "take_profits": [1.1006, 1.1012, 1.1018],
            "signal_id": "engine-signal",
        }
        result = calculate_levels(original, candles(), symbol="EURUSD")
        self.assertEqual(result["direction"], "BUY")
        self.assertEqual(result["signal_id"], "engine-signal")
        self.assertEqual(result["tp_sl_overlay"]["status"], "APPLIED")

    def test_sell_stop_and_targets_are_on_correct_sides(self):
        result = calculate_levels(self.signal("SELL"), candles(), symbol="EURUSD")
        self.assertGreater(result["stop_loss"], result["entry"])
        self.assertTrue(all(x < result["entry"] for x in result["take_profits"]))

    def test_costs_only_increase_target_distance(self):
        free = calculate_levels(self.signal(), candles(), symbol="EURUSD")
        charged = calculate_levels(
            self.signal(), candles(), symbol="EURUSD",
            spread_pips=0.8, commission_pips=0.7, slippage_pips=0.3,
        )
        self.assertGreater(
            charged["take_profits"][0] - 1.1,
            free["take_profits"][0] - 1.1,
        )

    def test_existing_large_levels_are_never_tightened(self):
        original = {
            "status": "SIGNAL", "side": "BUY", "entry": 1.1000,
            "stop_loss": 1.0950, "take_profits": [1.1100, 1.1200, 1.1300],
            "signal_id": "keep-id",
        }
        result = calculate_levels(original, candles(), symbol="EURUSD")
        self.assertLessEqual(result["stop_loss"], original["stop_loss"])
        for new, old in zip(result["take_profits"], original["take_profits"]):
            self.assertGreaterEqual(new, old)
        self.assertTrue(result["tp_sl_overlay"]["widen_only"])

    def test_non_signal_is_untouched(self):
        original = {"status": "WAIT", "message": "wait"}
        self.assertEqual(calculate_levels(original, candles(), symbol="EURUSD"), original)

    def test_insufficient_data_preserves_existing_levels(self):
        original = self.signal()
        result = calculate_levels(original, candles(12), symbol="EURUSD")
        self.assertEqual(result["stop_loss"], original["stop_loss"])
        self.assertEqual(result["take_profits"], original["take_profits"])
        self.assertEqual(result["tp_sl_overlay"]["status"], "UNCHANGED_INSUFFICIENT_CLOSED_BARS")

    def test_usdjpy_pip_precision(self):
        original = {
            "status": "SIGNAL", "side": "BUY", "entry": 150.0,
            "stop_loss": 149.99, "take_profits": [150.01, 150.02, 150.03],
        }
        rows = []
        p = 150.0
        for i in range(100):
            c = p + (0.018 if i % 9 < 5 else -0.014)
            rows.append({"ts": i*900000, "open": p, "high": max(p,c)+0.01,
                         "low": min(p,c)-0.01, "close": c})
            p = c
        result = calculate_levels(original, rows, symbol="USDJPY")
        self.assertEqual(result["tp_sl_overlay"]["status"], "APPLIED")
        self.assertEqual(result["stop_loss"], round(result["stop_loss"], 3))


if __name__ == "__main__":
    unittest.main()
