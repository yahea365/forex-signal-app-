import time

import httpx

from app.dukascopy_history_provider import fetch_dukascopy_m15
from app.elia_predictive_ai_v1 import _minimum_rows_for_horizon, predict_symbol, predictive_ai_snapshot


def _snapshot(count: int):
    now = int(time.time() * 1000)
    base_ts = now - 900_000 * count
    bars = {}
    for symbol, start in (("EURUSD", 1.0800), ("GBPUSD", 1.2700)):
        rows = []
        price = start
        for index in range(count):
            change = (0.000025 if (index // 35) % 2 == 0 else -0.000020)
            change += 0.000040 if index % 7 < 3 else -0.000030
            close = price + change
            rows.append({
                "ts": base_ts + index * 900_000,
                "open": price,
                "high": max(price, close) + 0.00008,
                "low": min(price, close) - 0.00008,
                "close": close,
                "complete": True,
            })
            price = close
        bars[symbol] = {"M15": rows}
    return {"bars": bars}


def test_predictive_ai_uses_mathematically_derived_horizon_history():
    assert _minimum_rows_for_horizon(2) == 246
    assert _minimum_rows_for_horizon(16) == 260
    assert _minimum_rows_for_horizon(96) == 437


def test_partial_history_reports_exact_missing_bars_instead_of_empty_horizons():
    result = predict_symbol(_snapshot(243), "EURUSD")
    assert result["state"] == "WAIT"
    assert result["horizon_readiness"]["30m"] == {
        "bars_used": 243, "bars_required": 246, "ready": False
    }
    assert result["horizons"]["30m"]["state"] == "WAIT"
    assert result["horizons"]["30m"]["bars_required"] == 246



def test_top_level_predictive_ai_reports_wait_when_both_pairs_lack_history():
    result = predictive_ai_snapshot(_snapshot(243))
    assert result["state"] == "WAIT"
    assert "تاریخچه" in result["reason"]

def test_shorter_horizons_can_be_evaluated_without_waiting_for_longest_horizon():
    result = predict_symbol(_snapshot(300), "EURUSD")
    assert result["horizons"]["30m"]["state"] != "WAIT"
    assert result["horizons"]["4h"]["state"] != "WAIT"
    assert result["horizons"]["24h"]["state"] == "WAIT"
    assert result["horizons"]["24h"]["bars_required"] == 437


class _FakeDukascopyClient:
    def __init__(self):
        self.calls = []

    def get(self, url):
        self.calls.append(url)
        request = httpx.Request("GET", url)
        # Simulate the HTTP status failure seen in Railway logs on one day.
        status = 503 if len(self.calls) == 1 else 404
        return httpx.Response(status, request=request)


def test_one_dukascopy_http_status_error_does_not_abort_remaining_days_or_pair():
    client = _FakeDukascopyClient()
    result = fetch_dukascopy_m15(
        days=7,
        now_ms=1_796_860_800_000,
        client=client,
    )
    assert set(result) == {"EURUSD", "GBPUSD"}
    assert len(client.calls) == 16  # 8 dates for each of the two pairs
