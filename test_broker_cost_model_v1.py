import unittest
from broker_cost_model_v1 import (
    BrokerCostProfile, load_profile, load_symbol_profiles,
    apply_costs_to_trades,
)


class BrokerCostModelTests(unittest.TestCase):
    def test_missing_values_never_default_to_zero(self):
        profile, missing = load_profile({})
        self.assertIsNone(profile)
        self.assertEqual(len(missing), 5)

    def test_commission_slippage_and_swap_debit_are_converted_to_pips(self):
        p = BrokerCostProfile(7.0, 10.0, 0.2, -0.5, -1.0)
        self.assertAlmostEqual(p.extra_cost_pips('BUY', 2), 1.9)
        self.assertAlmostEqual(p.extra_cost_pips('SELL', 1), 1.9)

    def test_positive_swap_credit_reduces_cost(self):
        p = BrokerCostProfile(0, 10, 0, 0.4, -0.2)
        self.assertAlmostEqual(p.extra_cost_pips('BUY', 2), -0.8)
        self.assertAlmostEqual(p.extra_cost_pips('SELL', 2), 0.4)

    def test_invalid_nonfinite_and_boolean_inputs_rejected(self):
        for vals in [(-1, 10, 0, 0, 0), (1, 0, 0, 0, 0),
                     (1, 10, -0.1, 0, 0), (float('nan'), 10, 0, 0, 0),
                     (1, float('inf'), 0, 0, 0), (True, 10, 0, 0, 0)]:
            with self.subTest(vals=vals), self.assertRaises(ValueError):
                BrokerCostProfile(*vals)

    def test_bad_side_and_rollover_count_rejected(self):
        p = BrokerCostProfile(1, 10, 0.1, -0.2, -0.3)
        with self.assertRaises(ValueError):
            p.extra_cost_pips('HOLD')
        with self.assertRaises(ValueError):
            p.extra_cost_pips('BUY', -1)
        with self.assertRaises(ValueError):
            p.extra_cost_pips('BUY', True)

    def test_environment_profile_parsing(self):
        env = {
            'BROKER_COMMISSION_RT_PER_LOT': '7',
            'BROKER_PIP_VALUE_PER_LOT': '10',
            'BROKER_SLIPPAGE_PIPS': '0.2',
            'BROKER_SWAP_LONG_PIPS': '-0.5',
            'BROKER_SWAP_SHORT_PIPS': '-1.0',
        }
        profile, missing = load_profile(env)
        self.assertEqual(missing, [])
        self.assertAlmostEqual(profile.extra_cost_pips('BUY', 2), 1.9)

    def test_symbol_profiles_are_independent_and_missing_is_fail_closed(self):
        env = {
            'EURUSD_BROKER_COMMISSION_RT_PER_LOT': '7',
            'EURUSD_BROKER_PIP_VALUE_PER_LOT': '10',
            'EURUSD_BROKER_SLIPPAGE_PIPS': '0.2',
            'EURUSD_BROKER_SWAP_LONG_PIPS': '-0.5',
            'EURUSD_BROKER_SWAP_SHORT_PIPS': '-1.0',
        }
        profiles, missing = load_symbol_profiles(env)
        self.assertIn('EUR/USD', profiles)
        self.assertNotIn('GBP/USD', profiles)
        self.assertEqual(len(missing['GBP/USD']), 5)
        self.assertNotIn('USD/JPY', profiles)
        self.assertEqual(len(missing['USD/JPY']), 5)

    def test_cost_application_requires_explicit_rollover_per_trade(self):
        p = BrokerCostProfile(7, 10, 0.2, -0.5, -1.0)
        trades = [{'side': 'BUY', 'net': 5.0}, {'side': 'SELL', 'net': -2.0}]
        with self.assertRaises(ValueError):
            apply_costs_to_trades(trades, p, [0])
        adjusted = apply_costs_to_trades(trades, p, [0, 1])
        self.assertAlmostEqual(adjusted[0]['net_after_broker_cost'], 4.1)
        self.assertAlmostEqual(adjusted[1]['net_after_broker_cost'], -3.9)
        self.assertEqual(trades[0]['net'], 5.0)  # input remains unchanged
        with self.assertRaises(ValueError):
            apply_costs_to_trades([{'side': 'BUY', 'net': float('nan')}], p, [0])


if __name__ == '__main__':
    unittest.main()
