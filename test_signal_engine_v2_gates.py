import unittest
from unittest.mock import patch
import signal_engine_v2 as engine

ROWS = [{'ts': i, 'open': 1.1, 'high': 1.101, 'low': 1.099, 'close': 1.1, 'complete': True}
        for i in range(150)]
BASE_SIGNAL = {
    'status': 'SIGNAL', 'symbol': 'EURUSD', 'mode': 'SCALP', 'side': 'BUY',
    'entry': 1.1000, 'stop_loss': 1.0985,
    'take_profits': [1.1015, 1.1030, 1.1045], 'score': 83,
    'indicators': {'ATR': 0.0010}, 'reasons': ['base checks passed'],
    'warnings': [], 'trends': {'H1': 'BUY', 'H4': 'BUY'}
}

class SignalEngineV2GateTests(unittest.TestCase):
    def run_gated(self, side='BUY', macd=None, structure='BULLISH', fake=False,
                  support=None, resistance=None, support_zones=None, resistance_zones=None):
        sig = dict(BASE_SIGNAL, side=side)
        if macd is None:
            macd = side
        context = {
            'state': structure, 'support': support, 'resistance': resistance,
            'support_zones': support_zones or [], 'resistance_zones': resistance_zones or [],
            'pivot_highs': [], 'pivot_lows': []
        }
        with patch.object(engine, 'analyze_v1', return_value=sig), \
             patch.object(engine, 'validate_bars', return_value=ROWS), \
             patch.object(engine, 'macd_state', return_value={'state': macd}), \
             patch.object(engine, 'market_structure', return_value=context), \
             patch.object(engine, 'false_breakout', return_value={
                 'detected': fake, 'direction': 'UP' if side == 'BUY' else 'DOWN'
             }):
            return engine.analyze({'mode': 'SCALP', 'now_ms': 9_999_999,
                                   'bars': {'M15': ROWS}})

    def test_bearish_structure_does_not_veto_countertrend_scalp_buy(self):
        r = self.run_gated(structure='BEARISH')
        self.assertEqual(r['status'], 'SIGNAL')
        self.assertTrue(r['market_context']['countertrend_vs_local_structure'])

    def test_bullish_structure_does_not_veto_countertrend_scalp_sell(self):
        r = self.run_gated(side='SELL', structure='BULLISH')
        self.assertEqual(r['status'], 'SIGNAL')
        self.assertTrue(r['market_context']['countertrend_vs_local_structure'])

    def test_opposing_macd_is_context_not_veto_when_structure_is_countertrend(self):
        r = self.run_gated(macd='SELL', structure='BEARISH')
        self.assertEqual(r['status'], 'SIGNAL')
        self.assertTrue(r['market_context']['macd_opposes_signal'])

    def test_false_breakout_in_signal_direction_blocks(self):
        r = self.run_gated(fake=True)
        self.assertEqual(r['status'], 'WAIT')
        self.assertIn('شکست جعلی', r['reason'])

    def test_nearby_resistance_blocks_buy(self):
        r = self.run_gated(resistance=1.1002)
        self.assertEqual(r['status'], 'WAIT')
        self.assertIn('مقاومت', r['reason'])

    def test_nearby_support_blocks_sell(self):
        r = self.run_gated(side='SELL', structure='RANGE', support=1.0998)
        self.assertEqual(r['status'], 'WAIT')
        self.assertIn('حمایت', r['reason'])

    def test_buy_pullback_touch_without_support_reclaim_is_blocked(self):
        zones = [{'lower': 1.0997, 'upper': 1.1001, 'mid': 1.0999,
                  'touches': 2, 'strength': 'MODERATE', 'distance_atr': 0.1}]
        r = self.run_gated(support_zones=zones)
        self.assertEqual(r['status'], 'WAIT')
        self.assertIn('بازپس‌گیری', r['reason'])
        self.assertEqual(r['market_context']['pullback']['status'], 'TOUCH_WITHOUT_RECLAIM')

    def test_buy_pullback_reclaim_is_reported_as_confirmed(self):
        zones = [{'lower': 1.0990, 'upper': 1.0995, 'mid': 1.0992,
                  'touches': 2, 'strength': 'MODERATE', 'distance_atr': 0.1}]
        r = self.run_gated(support_zones=zones)
        self.assertEqual(r['status'], 'SIGNAL')
        self.assertEqual(r['market_context']['pullback']['status'], 'CONFIRMED')
        self.assertEqual(r['market_context']['nearest_support']['touches'], 2)

    def test_sell_pullback_touch_without_resistance_rejection_is_blocked(self):
        zones = [{'lower': 1.0999, 'upper': 1.1003, 'mid': 1.1001,
                  'touches': 2, 'strength': 'MODERATE', 'distance_atr': 0.1}]
        r = self.run_gated(side='SELL', structure='BEARISH', resistance_zones=zones)
        self.assertEqual(r['status'], 'WAIT')
        self.assertIn('رد قیمت', r['reason'])
        self.assertEqual(r['market_context']['pullback']['status'], 'TOUCH_WITHOUT_RECLAIM')

    def test_aligned_context_keeps_signal_and_discloses_score(self):
        r = self.run_gated()
        self.assertEqual(r['status'], 'SIGNAL')
        self.assertIn('score_note', r)
        self.assertIn('احتمال آماری', r['score_note'])

    def test_missing_market_candles_cannot_bypass_context_gates(self):
        with patch.object(engine, 'analyze_v1', return_value=dict(BASE_SIGNAL)), \
             patch.object(engine, 'validate_bars', side_effect=ValueError('missing M15')):
            r = engine.analyze({'mode': 'SCALP', 'now_ms': 9_999_999, 'bars': {}})
        self.assertEqual(r['status'], 'WAIT')
        self.assertIn('تحلیل زمینه بازار کامل نشد', r['reason'])

    def test_unknown_market_structure_blocks_signal(self):
        r = self.run_gated(structure='UNKNOWN')
        self.assertEqual(r['status'], 'WAIT')
        self.assertIn('ساختار بازار', r['reason'])

    def test_too_tight_pivot_stop_falls_back_to_atr_stop(self):
        with patch.object(engine, 'analyze_v1', return_value=dict(BASE_SIGNAL)), \
             patch.object(engine, 'validate_bars', return_value=ROWS), \
             patch.object(engine, 'macd_state', return_value={'state': 'BUY'}), \
             patch.object(engine, 'market_structure', return_value={
                 'state': 'BULLISH', 'support': None, 'resistance': None,
                 'support_zones': [], 'resistance_zones': [],
                 'pivot_highs': [], 'pivot_lows': []
             }), \
             patch.object(engine, 'false_breakout', return_value={'detected': False, 'direction': None}), \
             patch.object(engine, '_pivots', return_value=([], [(len(ROWS)-4, 1.0993)])):
            r = engine.analyze({'mode': 'SCALP', 'now_ms': 9_999_999,
                                'bars': {'M15': ROWS, 'M5': ROWS}})
        self.assertEqual(r['status'], 'SIGNAL')
        self.assertEqual(r['stop_loss'], BASE_SIGNAL['stop_loss'])
        self.assertEqual(r['market_context']['pivot_points']['stop_reference'], 'ATR_FALLBACK')

    def test_strong_opposing_m5_momentum_blocks_scalp(self):
        with patch.object(engine, 'analyze_v1', return_value=dict(BASE_SIGNAL)), \
             patch.object(engine, 'validate_bars', return_value=ROWS), \
             patch.object(engine, 'indicators', return_value={'adx': 24.0, 'rsi': 40.0}), \
             patch.object(engine, 'trend', return_value='SELL'), \
             patch.object(engine, 'macd_state', return_value={'state': 'BUY'}), \
             patch.object(engine, 'market_structure', return_value={
                 'state': 'BULLISH', 'support': None, 'resistance': None,
                 'support_zones': [], 'resistance_zones': [],
                 'pivot_highs': [], 'pivot_lows': []
             }), \
             patch.object(engine, 'false_breakout', return_value={'detected': False, 'direction': None}):
            r = engine.analyze({'mode': 'SCALP', 'now_ms': 9_999_999,
                                'bars': {'M15': ROWS, 'M5': ROWS}})
        self.assertEqual(r['status'], 'WAIT')
        self.assertIn('M5', r['reason'])

    def test_mild_opposing_m5_momentum_is_warning_not_veto(self):
        with patch.object(engine, 'analyze_v1', return_value=dict(BASE_SIGNAL)), \
             patch.object(engine, 'validate_bars', return_value=ROWS), \
             patch.object(engine, 'indicators', return_value={'adx': 24.0, 'rsi': 49.0}), \
             patch.object(engine, 'trend', return_value='SELL'), \
             patch.object(engine, 'macd_state', return_value={'state': 'BUY'}), \
             patch.object(engine, 'market_structure', return_value={
                 'state': 'BULLISH', 'support': None, 'resistance': None,
                 'support_zones': [], 'resistance_zones': [],
                 'pivot_highs': [], 'pivot_lows': []
             }), \
             patch.object(engine, 'false_breakout', return_value={'detected': False, 'direction': None}):
            r = engine.analyze({'mode': 'SCALP', 'now_ms': 9_999_999,
                                'bars': {'M15': ROWS, 'M5': ROWS}})
        self.assertEqual(r['status'], 'SIGNAL')
        self.assertTrue(r['micro_context']['opposes_signal'])
        self.assertIn('M5', ' '.join(r['warnings']))

if __name__ == '__main__':
    unittest.main(verbosity=2)
