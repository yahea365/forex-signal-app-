import sqlite3
import time
from datetime import datetime, timezone

import httpx

from app.dukascopy_history_provider import fetch_dukascopy_m15
from app.elia_predictive_ai_v1 import _minimum_rows_for_horizon, _rows, predict_symbol, predictive_ai_snapshot
from app.forecast_calibration import merge_persisted_market_history, record_and_resolve
from biquote_fx_feed import BiQuoteFxFeed, CANDLE_LIMITS, FRAMES


def _snapshot(m15_count: int, h4_count: int | None = None):
    now = int(time.time() * 1000)
    h4_count = m15_count if h4_count is None else h4_count
    bars = {}
    for symbol, start in (("EURUSD", 1.0800), ("GBPUSD", 1.2700)):
        frames = {}
        for timeframe, count, duration in (
            ("M15", m15_count, 900_000),
            ("H4", h4_count, 14_400_000),
        ):
            base_ts = now - duration * count
            rows = []
            price = start
            for index in range(count):
                change = (0.000025 if (index // 35) % 2 == 0 else -0.000020)
                change += 0.000040 if index % 7 < 3 else -0.000030
                close = price + change
                rows.append({
                    "ts": base_ts + index * duration,
                    "open": price,
                    "high": max(price, close) + 0.00008,
                    "low": min(price, close) - 0.00008,
                    "close": close,
                    "complete": True,
                })
                price = close
            frames[timeframe] = rows
        bars[symbol] = frames
    return {"bars": bars}


def test_predictive_ai_uses_native_timeframe_history_requirements():
    assert _minimum_rows_for_horizon(2) == 174
    assert _minimum_rows_for_horizon(16) == 188
    assert _minimum_rows_for_horizon(6) == 178


def test_partial_history_reports_exact_missing_bars_and_timeframes():
    result = predict_symbol(_snapshot(160, 160), "EURUSD")
    assert result["state"] == "WAIT"
    assert result["horizon_readiness"]["30m"] == {
        "timeframe": "M15", "bars_used": 160, "bars_required": 174, "ready": False
    }
    assert result["horizon_readiness"]["24h"] == {
        "timeframe": "H4", "bars_used": 160, "bars_required": 178, "ready": False
    }
    assert result["horizons"]["30m"]["state"] == "WAIT"


def test_native_m15_and_h4_history_can_evaluate_all_prediction_horizons():
    result = predict_symbol(_snapshot(192, 200), "EURUSD")
    assert result["horizons"]["30m"]["state"] != "WAIT"
    assert result["horizons"]["4h"]["state"] != "WAIT"
    assert result["horizons"]["24h"]["state"] != "WAIT"
    assert result["horizons"]["24h"]["timeframe"] == "H4"


def test_top_level_predictive_ai_reports_wait_when_both_pairs_lack_history():
    result = predictive_ai_snapshot(_snapshot(160, 160))
    assert result["state"] == "WAIT"
    assert "تاریخچه" in result["reason"]


class _FakeDukascopyClient:
    def __init__(self):
        self.calls = []

    def get(self, url):
        self.calls.append(url)
        request = httpx.Request("GET", url)
        status = 503 if len(self.calls) == 1 else 404
        return httpx.Response(status, request=request)


def test_one_dukascopy_http_status_error_does_not_abort_remaining_days_or_pair():
    client = _FakeDukascopyClient()
    result = fetch_dukascopy_m15(days=7, now_ms=1_796_860_800_000, client=client)
    assert set(result) == {"EURUSD", "GBPUSD"}
    assert len(client.calls) == 16


class _FakeBiQuoteResponse:
    status_code = 200

    def __init__(self, bars):
        self._bars = bars

    def json(self):
        return {"bars": self._bars}


class _FakeBiQuoteClient:
    def __init__(self, now_ms):
        self.now_ms = now_ms
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        interval = params["interval"]
        timeframe = next(tf for tf, (name, _duration) in FRAMES.items() if name == interval)
        duration = FRAMES[timeframe][1]
        bars = []
        for i in range(65):
            ts = self.now_ms - duration * (65 - i)
            stamp = datetime.fromtimestamp(ts / 1000, tz=timezone.utc).isoformat().replace("+00:00", "Z")
            price = 1.08 + i * 0.00001
            bars.append({"openTime": stamp, "open": price, "high": price + 0.0001,
                         "low": price - 0.0001, "close": price + 0.00002, "isOpen": False})
        return _FakeBiQuoteResponse(bars)


def test_biquote_requests_documented_rolling_limits_by_timeframe():
    now_ms = int(time.time() * 1000)
    client = _FakeBiQuoteClient(now_ms)
    feed = BiQuoteFxFeed(on_quote=lambda *_: None, on_candles=lambda *_: None, http_client=client)
    feed.refresh_candles(now_ms=now_ms)
    requested = {}
    for _url, params in client.calls:
        interval = params["interval"]
        timeframe = next(tf for tf, (name, _duration) in FRAMES.items() if name == interval)
        requested[timeframe] = params["limit"]
    assert requested == CANDLE_LIMITS
    assert len(client.calls) == 10


def test_calibration_uses_per_horizon_origin_for_h4_forecast(tmp_path, monkeypatch):
    db_path = tmp_path / "forecast-calibration.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db_path))
    snapshot = _snapshot(300, 200)
    m15 = snapshot["bars"]["EURUSD"]["M15"]
    h4 = snapshot["bars"]["EURUSD"]["H4"]
    origin_ts = h4[-10]["ts"] + 14_400_000
    result = {
        "symbols": {
            "EURUSD": {
                "as_of_ms": m15[-1]["ts"] + 900_000,
                "last_close": m15[-1]["close"],
                "horizons": {
                    "24h": {
                        "probability_down_pct": 30,
                        "probability_flat_pct": 40,
                        "probability_up_pct": 30,
                        "as_of_ms": origin_ts,
                        "timeframe": "H4",
                        "last_close": 1.23456,
                        "flat_threshold": 0.0007,
                    }
                },
            }
        }
    }
    record_and_resolve("predictive_ai", result, snapshot)
    with sqlite3.connect(db_path) as con:
        row = con.execute(
            "SELECT origin_ts,target_ts,origin_close,flat_threshold FROM forecast_calibration_ledger"
        ).fetchone()
    assert row[0] == origin_ts
    assert row[1] == origin_ts + 96 * 900_000
    assert abs(row[2] - 1.23456) < 1e-10
    assert abs(row[3] - 0.0007) < 1e-10


def test_calibration_resolves_by_bar_count_across_weekend_gap(tmp_path, monkeypatch):
    db_path = tmp_path / "weekend-calibration.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db_path))
    snapshot = _snapshot(130, 180)
    m15 = snapshot["bars"]["EURUSD"]["M15"]
    # Simulate the Friday-close to Sunday-open gap after bar 50.
    for index in range(51, len(m15)):
        m15[index]["ts"] += 48 * 60 * 60 * 1000
    origin_ts = m15[10]["ts"] + 900_000
    result = {
        "symbols": {
            "EURUSD": {
                "as_of_ms": m15[-1]["ts"] + 900_000,
                "last_close": m15[-1]["close"],
                "horizons": {
                    "24h": {
                        "probability_down_pct": 20,
                        "probability_flat_pct": 30,
                        "probability_up_pct": 50,
                        "as_of_ms": origin_ts,
                        "timeframe": "M15",
                        "last_close": 1.0,
                        "flat_threshold": 0.0001,
                    }
                },
            }
        }
    }
    record_and_resolve("predictive_ai", result, snapshot)
    record_and_resolve("predictive_ai", result, snapshot)
    with sqlite3.connect(db_path) as con:
        row = con.execute(
            "SELECT outcome,resolved_ts FROM forecast_calibration_ledger"
        ).fetchone()
    expected_index = 11 + 96
    assert row[0] == 2
    assert row[1] == m15[expected_index]["ts"]


def test_h4_continuity_accepts_friday_to_monday_holiday_reopen():
    friday = int(datetime(2026, 12, 4, 16, tzinfo=timezone.utc).timestamp() * 1000)
    rows = []
    for index in range(180):
        ts = friday + index * 14_400_000
        if index >= 1:
            ts += 4 * 86_400_000
        price = 1.08 + index * 0.00001
        rows.append({"ts": ts, "open": price, "high": price + 0.0001,
                     "low": price - 0.0001, "close": price + 0.00002})
    parsed, stamps = _rows({"bars": {"EURUSD": {"H4": rows}}}, "EURUSD", "H4")
    assert len(parsed) == 180
    assert len(stamps) == 180


def test_calibration_resolves_h4_horizon_from_h4_bars_not_short_m15_window(tmp_path, monkeypatch):
    db_path = tmp_path / "native-h4-calibration.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db_path))
    snapshot = _snapshot(20, 30)
    h4 = snapshot["bars"]["EURUSD"]["H4"]
    origin_ts = h4[-8]["ts"] + 14_400_000
    result = {
        "symbols": {
            "EURUSD": {
                "horizons": {
                    "24h": {
                        "timeframe": "H4", "probability_down_pct": 20,
                        "probability_flat_pct": 20, "probability_up_pct": 60,
                        "as_of_ms": origin_ts, "last_close": h4[-8]["close"],
                        "flat_threshold": 0.00001,
                    }
                }
            }
        }
    }
    record_and_resolve("predictive_ai", result, snapshot)
    record_and_resolve("predictive_ai", result, snapshot)
    with sqlite3.connect(db_path) as con:
        row = con.execute(
            "SELECT outcome,resolved_ts FROM forecast_calibration_ledger WHERE horizon='24h'"
        ).fetchone()
    assert row is not None
    assert row[0] == 2
    assert row[1] == h4[-1]["ts"]


def test_calibration_flat_threshold_uses_absolute_price_units():
    from app.forecast_calibration import _classify
    assert _classify(1.1000, 1.1005, 0.0011) == 1
    assert _classify(1.1000, 1.1020, 0.0011) == 2


def test_persisted_ohlc_history_extends_forecast_model_input(tmp_path, monkeypatch):
    db_path = tmp_path / "forecast-model-history.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db_path))
    full = _snapshot(20, 30)
    empty_result = {"symbols": {"EURUSD": {"horizons": {}}}}
    record_and_resolve("predictive_ai", empty_result, full)

    short = {
        "bars": {
            "EURUSD": {
                timeframe: rows[-5:]
                for timeframe, rows in full["bars"]["EURUSD"].items()
            }
        }
    }
    merged = merge_persisted_market_history(short)
    assert len(merged["bars"]["EURUSD"]["M15"]) == 20
    assert len(merged["bars"]["EURUSD"]["H4"]) == 30
    assert len(short["bars"]["EURUSD"]["M15"]) == 5
    assert merged["bars"]["EURUSD"]["M15"][0]["open"] > 0
    assert merged["bars"]["EURUSD"]["M15"][0]["complete"] is True


def test_temperature_calibration_is_rejected_when_holdout_metrics_worsen(tmp_path, monkeypatch):
    import json
    import app.forecast_calibration as calibration
    db_path = tmp_path / "no-worse-calibration.sqlite3"
    monkeypatch.setenv("FX_APP_DB_PATH", str(db_path))
    with calibration.closing(calibration._connect()) as con:
        for index in range(150):
            actual = index % 3
            probs = [0.01, 0.01, 0.01]
            probs[actual] = 0.98
            con.execute(
                """INSERT INTO forecast_calibration_ledger
                (engine,symbol,horizon,origin_ts,target_ts,origin_close,flat_threshold,
                 probabilities,created_at,timeframe,outcome,resolved_ts)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                ("predictive_ai", "EURUSD", "24h", 1_700_000_000_000 + index * 900_000,
                 1_700_000_000_000 + (index + 96) * 900_000, 1.1, 0.0001,
                 json.dumps(probs), "test", "M15", actual, 1_700_000_000_000 + index * 900_000),
            )
        con.commit()
    monkeypatch.setattr(calibration, "_fit_temperature", lambda _records: 10.0)
    snapshot = _snapshot(20, 30)
    payload = {
        "timeframe": "M15", "as_of_ms": snapshot["bars"]["EURUSD"]["M15"][-1]["ts"] + 900_000,
        "last_close": 1.1, "flat_threshold": 0.0001,
        "probability_down_pct": 90, "probability_flat_pct": 5, "probability_up_pct": 5,
    }
    result = {"symbols": {"EURUSD": {"horizons": {"24h": payload}}}}
    record_and_resolve("predictive_ai", result, snapshot)
    assert payload["calibration"] == "NO_IMPROVEMENT"
    assert payload["calibration_temperature"] is None
    assert payload["probability_down_pct"] == 90
    assert payload["probability_flat_pct"] == 5
    assert payload["probability_up_pct"] == 5
