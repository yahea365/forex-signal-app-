from types import SimpleNamespace

from app.elia_v3_adapter import _swing_reversal_confirmation


def _bars(direction="BUY", count=70, frame_ms=3_600_000, breakout=True):
    rows = []
    price = 1.08
    for i in range(count):
        step = 0.00015 if direction == "BUY" else -0.00015
        nxt = price + step
        high, low = max(price, nxt) + 0.00003, min(price, nxt) - 0.00003
        rows.append(SimpleNamespace(time=str((i + 1) * frame_ms), open=price,
                                    high=high, low=low, close=nxt))
        price = nxt
    last = rows[-1]
    if breakout:
        jump = 0.003 if direction == "BUY" else -0.003
        close = last.close + jump
    else:
        close = rows[-2].close + (0.00001 if direction == "BUY" else -0.00001)
    rows[-1] = SimpleNamespace(time=last.time, open=last.open,
                               high=max(last.high, close), low=min(last.low, close),
                               close=close)
    return rows


def test_swing_reversal_requires_h1_h4_alignment_and_closed_h1_break():
    result = _swing_reversal_confirmation("BUY", _bars("BUY"), _bars("BUY", frame_ms=14_400_000))
    assert result["confirmed"] is True
    assert result["checks"]["h1_h4_aligned"] is True
    assert result["checks"]["h1_structure_break"] is True


def test_swing_reversal_does_not_confirm_without_structure_break():
    result = _swing_reversal_confirmation("BUY", _bars("BUY", breakout=False),
                                          _bars("BUY", frame_ms=14_400_000, breakout=False))
    assert result["confirmed"] is False
    assert result["reason"] == "REVERSAL_NOT_FULLY_CONFIRMED"


def test_swing_reversal_does_not_confirm_when_h1_and_h4_disagree():
    result = _swing_reversal_confirmation("BUY", _bars("BUY"),
                                          _bars("SELL", frame_ms=14_400_000))
    assert result["confirmed"] is False
