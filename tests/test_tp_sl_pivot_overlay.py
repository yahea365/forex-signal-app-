import math
import unittest

from app.quant_lab.tp_sl_pivot_overlay import calculate_levels


def candles(n=100, start=1.1000):
    out = []
    previous = start
    for i in range(n):
        close = start + math.sin(i * 0.37) * 0.00055
        op = previous
        out.append({
            "ts": i * 900000,
            "open": op,
            "high": max(op, close) + 0.00010,
            "low": min(op, close) - 0.00010,
            "close": close,
        })
        previous = close
    return out


class PivotOverlayTests(unittest.TestCase):
    def signal(self, side="BUY"):
        entry = candles()[-1]["close"]
        if side == "BUY":
            stop = entry - 0.0006
            targets = [entry + 0.0001, entry + 0.0002, entry + 0.0003]
        else:
            stop = entry + 0.0006
            targets = [entry - 0.0001, entry - 0.0002, entry - 0.0003]
        return {
            "status": "SIGNAL", "side": side, "entry": entry,
            "stop_loss": stop, "take_profits": targets, "signal_id": "stable-id",
        }

    def test_only_levels_change_and_signal_identity_is_preserved(self):
        original = self.signal()
        result = calculate_levels(original, candles(), symbol="EURUSD")
        self.assertEqual(result["status"], original["status"])
        self.assertEqual(result["side"], original["side"])
        self.assertEqual(result["entry"], original["entry"])
        self.assertEqual(result["signal_id"], original["signal_id"])
        self.assertEqual(result["tp_sl_overlay"]["status"], "APPLIED")
        self.assertLessEqual(result["stop_loss"], original["stop_loss"])

    def test_active_adapter_schema_uses_direction_without_status_field(self):
        entry = candles()[-1]["close"]
        original = {
            "direction": "BUY", "entry": entry,
            "stop_loss": entry - 0.0006,
            "take_profits": [entry + 0.0001, entry + 0.0002, entry + 0.0003],
            "signal_id": "engine-signal",
        }
        result = calculate_levels(original, candles(), symbol="EURUSD")
        self.assertEqual(result["direction"], "BUY")
        self.assertEqual(result["signal_id"], "engine-signal")
        self.assertEqual(result["tp_sl_overlay"]["status"], "APPLIED")

    def test_sell_stop_and_targets_are_on_correct_sides(self):
        original = self.signal("SELL")
        result = calculate_levels(original, candles(), symbol="EURUSD")
        self.assertGreater(result["stop_loss"], result["entry"])
        self.assertTrue(all(x < result["entry"] for x in result["take_profits"]))

    def test_costs_only_increase_target_distance(self):
        original = self.signal()
        free = calculate_levels(original, candles(), symbol="EURUSD")
        charged = calculate_levels(
            original, candles(), symbol="EURUSD",
            spread_pips=2.0, commission_pips=1.0, slippage_pips=1.0,
        )
        self.assertGreater(
            charged["take_profits"][0] - original["entry"],
            free["take_profits"][0] - original["entry"],
        )

    def test_existing_large_levels_are_never_tightened(self):
        entry = candles()[-1]["close"]
        original = {
            "status": "SIGNAL", "side": "BUY", "entry": entry,
            "stop_loss": entry - 0.005,
            "take_profits": [entry + 0.01, entry + 0.02, entry + 0.03],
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
        rows = []
        start = 150.0
        previous = start
        for i in range(100):
            close = start + math.sin(i * 0.37) * 0.08
            op = previous
            rows.append({
                "ts": i * 900000, "open": op,
                "high": max(op, close) + 0.01,
                "low": min(op, close) - 0.01, "close": close,
            })
            previous = close
        entry = rows[-1]["close"]
        original = {
            "status": "SIGNAL", "side": "BUY", "entry": entry,
            "stop_loss": entry - 0.10,
            "take_profits": [entry + 0.01, entry + 0.02, entry + 0.03],
        }
        result = calculate_levels(original, rows, symbol="USDJPY")
        self.assertEqual(result["tp_sl_overlay"]["status"], "APPLIED")
        self.assertEqual(result["stop_loss"], round(result["stop_loss"], 3))


if __name__ == "__main__":
    unittest.main()
