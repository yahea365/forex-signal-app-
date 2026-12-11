from __future__ import annotations

from app import elia_ai_engine_v3 as engine


def _bars():
    return [engine.Bar(str(i), 1.1 + i * 0.0001, 1.101 + i * 0.0001,
                       1.099 + i * 0.0001, 1.1005 + i * 0.0001)
            for i in range(60)]


def _patch_soft_risk_helpers(monkeypatch):
    monkeypatch.setattr(engine, "_quality", lambda snapshot: (True, []))
    monkeypatch.setattr(engine, "_valid_bars", lambda bars, n=30: True)
    monkeypatch.setattr(engine, "_trend", lambda bars: 1)
    monkeypatch.setattr(engine, "market_regime",
                        lambda bars: {"state": "RANGE", "kama": -1, "adx": 10})
    monkeypatch.setattr(engine, "_pullback_reclaim", lambda bars, direction: (True, {"reason": "TEST"}))
    monkeypatch.setattr(engine, "_trend_continuation", lambda bars, direction, limit=1.8: (False, {"reason": "TEST"}))
    monkeypatch.setattr(engine, "_atr", lambda bars, period=14: 0.001)
    monkeypatch.setattr(engine, "_rsi", lambda bars, period=14: 75.0)
    monkeypatch.setattr(engine, "_extension_atr", lambda bars: 2.5)
    monkeypatch.setattr(engine, "_volatility_ratio", lambda bars: 3.2)
    monkeypatch.setattr(engine, "_cost_pips", lambda snapshot: 0.5)


def test_swing_soft_risks_reduce_score_but_do_not_veto(monkeypatch):
    _patch_soft_risk_helpers(monkeypatch)
    bars = _bars()
    snapshot = engine.MarketSnapshot("EURUSD", 1.1, 1.10005, m5=bars, m15=bars,
                                     h1=bars, h4=bars, d1=bars)
    signal = engine.swing(snapshot)
    assert signal is not None
    assert signal.engine == "SWING"
    assert signal.score < 3.0
    assert any("رنج" in reason for reason in signal.rationale)


def test_multi_day_soft_risks_reduce_score_but_do_not_veto(monkeypatch):
    _patch_soft_risk_helpers(monkeypatch)
    bars = _bars()
    snapshot = engine.MarketSnapshot("EURUSD", 1.1, 1.10005, h4=bars, d1=bars)
    signal = engine.multi_day(snapshot)
    assert signal is not None
    assert signal.engine == "MULTI_DAY"
    assert signal.score < 4.0
    assert any("رنج" in reason for reason in signal.rationale)
