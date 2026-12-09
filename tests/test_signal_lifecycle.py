from datetime import datetime, timezone

from audit_store import record_scan, get_signal_history, review_signal_outcomes


def _record(tmp_path, monkeypatch, mode="SCALP", signal_ts=1_800_000_000_000):
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "lifecycle.sqlite3"))
    recorded = datetime.fromtimestamp(signal_ts / 1000, tz=timezone.utc).isoformat()
    result = {
        "generated_at_ms": signal_ts,
        "summary": {"signals": 1, "waiting": 0},
        "symbols": {"EURUSD": {mode: {
            "status": "SIGNAL", "signal_id": f"test:{mode}:{signal_ts}",
            "signal_candle_ts_ms": signal_ts,
            "side": "BUY", "score": 82, "entry": 1.1000,
            "stop_loss": 1.0980,
            "take_profits": [1.1020, 1.1040, 1.1060],
        }}},
    }
    record_scan(result, recorded)
    return recorded


def _candle(ts, low, high, close=1.1002, open_=1.1000):
    return {"ts": ts, "open": open_, "high": high, "low": low, "close": close}


def test_lifecycle_marks_each_target_and_terminal_tp3(tmp_path, monkeypatch):
    signal_ts = 1_800_000_000_000
    _record(tmp_path, monkeypatch, signal_ts=signal_ts)
    candles = [
        _candle(signal_ts + 300_000, 1.0998, 1.1005),  # entry only
        _candle(signal_ts + 600_000, 1.1004, 1.1022, close=1.1020, open_=1.1006),  # TP1
        _candle(signal_ts + 900_000, 1.1010, 1.1042, close=1.1040, open_=1.1020),  # TP2
        _candle(signal_ts + 1_200_000, 1.1030, 1.1062, close=1.1060, open_=1.1040),  # TP3
    ]
    result = review_signal_outcomes(
        {"bars": {"EURUSD": {"M5": candles}}, "quotes": {}},
        now_ms=signal_ts + 1_300_000,
    )
    item = get_signal_history()["items"][0]
    assert result["reviewed"] == 1
    assert item["lifecycle"]["status"] == "TP3_HIT"
    assert item["lifecycle"]["target_hits"] == [1, 2, 3]
    assert item["lifecycle"]["terminal_reason"]


def test_stop_loss_wins_ambiguous_same_candle_as_conservative_rule(tmp_path, monkeypatch):
    signal_ts = 1_800_000_000_000
    _record(tmp_path, monkeypatch, signal_ts=signal_ts)
    candles = [_candle(signal_ts + 300_000, 1.0970, 1.1030)]
    review_signal_outcomes(
        {"bars": {"EURUSD": {"M5": candles}}, "quotes": {}},
        now_ms=signal_ts + 400_000,
    )
    item = get_signal_history()["items"][0]
    assert item["lifecycle"]["status"] == "STOP_LOSS"
    assert item["lifecycle"]["ambiguous_candle_resolved"] == "conservative_stop_first"


def test_scalp_expires_if_entry_was_never_touched(tmp_path, monkeypatch):
    signal_ts = 1_800_000_000_000
    _record(tmp_path, monkeypatch, signal_ts=signal_ts)
    candles = [_candle(signal_ts + 300_000, 1.0970, 1.0990, close=1.0985, open_=1.0980)]
    review_signal_outcomes(
        {"bars": {"EURUSD": {"M5": candles}}, "quotes": {}},
        now_ms=signal_ts + 20 * 60_000,
    )
    item = get_signal_history()["items"][0]
    assert item["lifecycle"]["status"] == "EXPIRED"
    assert "ورود لمس نشد" in item["lifecycle"]["terminal_reason"]


def test_history_exposes_lifecycle_separately_from_signal_record(tmp_path, monkeypatch):
    signal_ts = 1_800_000_000_000
    _record(tmp_path, monkeypatch, signal_ts=signal_ts)
    item = get_signal_history()["items"][0]
    assert item["result"]["status"] == "SIGNAL"
    assert item["lifecycle"]["status"] == "WAITING_ENTRY"
    assert item["lifecycle"]["target_hits"] == []


def test_predictive_ai_high_reversal_risk_creates_advisory_alert(tmp_path, monkeypatch):
    signal_ts = 1_800_000_000_000
    _record(tmp_path, monkeypatch, mode="SWING", signal_ts=signal_ts)
    candles = [_candle(signal_ts + 60 * 60_000, 1.0998, 1.1005)]
    result = review_signal_outcomes(
        {"bars": {"EURUSD": {"H1": candles}}, "quotes": {}},
        scan_result={"research_forecasts": {"predictive_ai_by_symbol": {
            "EURUSD": {"reversal_risk_pct": 91.0}
        }}},
        now_ms=signal_ts + 4 * 60 * 60_000,
    )
    item = get_signal_history()["items"][0]
    assert len(result["alerts"]) == 1
    assert item["lifecycle"]["risk_alert"]["type"] == "POSITION_REVERSAL_RISK"
    assert item["lifecycle"]["risk_alert"]["predictive_ai_reversal_risk_pct"] == 91.0
    assert item["lifecycle"]["risk_alert"]["execution_enabled"] is False
    assert item["lifecycle"]["status"] == "REVERSAL_WARNING"
    assert "بستن دستی" in item["lifecycle"]["terminal_reason"]


def test_history_marks_fresh_bid_side_quote_and_estimated_pnl(tmp_path, monkeypatch):
    signal_ts = 1_800_000_000_000
    _record(tmp_path, monkeypatch, signal_ts=signal_ts)
    quote_ts = signal_ts + 600_000
    review_signal_outcomes(
        {"bars": {"EURUSD": {"M5": [_candle(signal_ts + 300_000, 1.0998, 1.1005)]}},
         "quotes": {"EURUSD": {"bid": 1.1010, "ask": 1.1012, "ts": quote_ts}}},
        now_ms=quote_ts + 10_000,
    )
    life = get_signal_history()["items"][0]["lifecycle"]
    assert life["last_price"] == 1.1010
    assert life["last_price_status"] == "FRESH"
    assert life["floating_pnl_pips_estimate"] == 10.0
