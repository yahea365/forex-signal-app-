from signal_outcome_review import review_signal_outcome


def signal():
    return {"symbol": "EURUSD", "mode": "SWING", "side": "BUY",
            "entry": 1.1000, "stop_loss": 1.0900,
            "recorded_at": "2024-01-01T00:00:00+00:00",
            "result": {"take_profits": [1.1100, 1.1200, 1.1300]}}


def candle(ts, high, low):
    return {"ts": ts, "high": high, "low": low}


BASE = 1704067200000


def test_tp1_is_recorded_from_closed_ohlc_proxy():
    result = review_signal_outcome(signal(), [candle(BASE + 3_600_000, 1.1110, 1.1005)], "H1")
    assert result["status"] == "TP1_HIT"
    assert result["highest_target_hit"] == 1
    assert result["execution_result_confirmed"] is False


def test_stop_loss_before_target_is_recorded():
    result = review_signal_outcome(signal(), [candle(BASE + 3_600_000, 1.1050, 1.0890)], "H1")
    assert result["status"] == "SL_HIT"


def test_same_candle_tp_and_sl_is_ambiguous():
    result = review_signal_outcome(signal(), [candle(BASE + 3_600_000, 1.1110, 1.0890)], "H1")
    assert result["status"] == "AMBIGUOUS_SAME_CANDLE"


def test_stop_after_tp1_is_not_mislabeled_as_plain_stop():
    result = review_signal_outcome(signal(), [
        candle(BASE + 3_600_000, 1.1110, 1.1005),
        candle(BASE + 7_200_000, 1.1050, 1.0890),
    ], "H1")
    assert result["status"] == "STOP_AFTER_TP1"
    assert result["highest_target_hit"] == 1


def test_missing_historical_coverage_is_not_guessed():
    result = review_signal_outcome(signal(), [candle(BASE + 8_000_000, 1.1050, 1.1005)], "H1")
    assert result["status"] == "INSUFFICIENT_HISTORY"


def test_no_post_signal_candles_remains_pending():
    result = review_signal_outcome(signal(), [candle(BASE, 1.1050, 1.1005)], "H1")
    assert result["status"] == "PENDING"
