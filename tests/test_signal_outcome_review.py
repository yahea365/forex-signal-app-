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

def test_sell_signal_target_touch_is_reviewed():
    sell = signal()
    sell["side"] = "SELL"
    sell["stop_loss"] = 1.1100
    sell["result"]["take_profits"] = [1.0900, 1.0800, 1.0700]
    result = review_signal_outcome(sell, [candle(BASE + 3_600_000, 1.0990, 1.0890)], "H1")
    assert result["status"] == "TP1_HIT"


def test_history_review_api_returns_outcome_contract(monkeypatch):
    import sys
    from pathlib import Path
    from fastapi.testclient import TestClient

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
    import api_server

    recorded = signal()
    monkeypatch.setattr(api_server, "get_signal_history",
                        lambda limit: {"items": [recorded], "count": 1, "persistent": True})
    bars = [candle(BASE + 3_600_000, 1.1110, 1.1005)]
    monkeypatch.setattr(api_server, "validate_bars", lambda raw, timeframe, now: bars)
    monkeypatch.setattr(api_server, "_state", {"snapshot": {"bars": {"EURUSD": {"H1": []}}}})
    monkeypatch.setenv("FX_ALLOWED_HOSTS", "agent.example.test")
    client = TestClient(api_server.app, base_url="https://agent.example.test")
    response = client.get("/api/history/review?limit=10")
    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["review"]["status"] == "TP1_HIT"
    assert payload["execution_result_confirmed"] is False
