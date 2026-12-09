from news_signal_context_v1 import _closed_m5_reaction


def test_first_complete_m5_candle_containing_release_is_measured():
    event_at = 12 * 60 * 60 * 1000 + 2 * 60 * 1000 + 30 * 1000
    now = 12 * 60 * 60 * 1000 + 6 * 60 * 1000
    bars = [
        {"ts": 12 * 60 * 60 * 1000 - 5 * 60 * 1000,
         "close": 1.1000, "complete": True},
        {"ts": 12 * 60 * 60 * 1000,
         "close": 1.1010, "complete": True},
        {"ts": 12 * 60 * 60 * 1000 + 5 * 60 * 1000,
         "close": 1.1020, "complete": True},
    ]

    result = _closed_m5_reaction(bars, event_at, now, 0.0001)

    assert result["status"] == "measured"
    assert result["observed_candle_open_ms"] == 12 * 60 * 60 * 1000
    assert result["change_pips"] == 10.0
    assert result["direction"] == "UP"
