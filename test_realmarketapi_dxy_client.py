from datetime import datetime, timedelta, timezone

from realmarketapi_dxy_client import (
    BASE_URL, RealMarketDxyClient, normalize_dxy_history,
)

NOW = int(datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)


def payload(count=30, direction="up"):
    rows = []
    end = datetime.fromtimestamp(NOW / 1000, tz=timezone.utc).replace(minute=0, second=0, microsecond=0)
    # Last returned candle is the most recently completed hour.
    for i in range(count):
        close_time = end - timedelta(hours=(count - 1 - i))
        open_time = close_time - timedelta(hours=1)
        base = 100 + i * (0.15 if direction == "up" else -0.15)
        rows.append({
            "symbolCode": "DXY", "openTime": open_time.isoformat().replace("+00:00", "Z"),
            "openPrice": base - 0.02, "highPrice": base + 0.08,
            "lowPrice": base - 0.08, "closePrice": base,
            "volume": 10,
        })
    # Provider documents newest-first ordering.
    return {"data": list(reversed(rows)), "totalCount": count, "currentPage": 1, "totalPages": 1}


class FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self.body = payload() if body is None else body

    def json(self):
        return self.body


class FakeHttp:
    def __init__(self, response=None):
        self.response = response or FakeResponse()
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def test_valid_history_normalizes_to_closed_h1_context():
    result = normalize_dxy_history(payload(), now_ms=NOW)
    assert result["status"] == "valid"
    assert result["timeframe"] == "H1"
    assert result["source"] == "RealMarketAPI:DXY"
    assert result["trend"] in {"BUY", "SELL", "NEUTRAL"}
    assert result["value"] > 0
    assert result["ts"] <= NOW


def test_missing_key_fails_closed_without_request():
    http = FakeHttp()
    client = RealMarketDxyClient(api_key="", http_client=http)
    result = client.fetch(now_ms=NOW)
    assert result["status"] == "unknown"
    assert http.calls == []


def test_client_uses_documented_history_endpoint_and_keeps_key_out_of_result():
    http = FakeHttp()
    client = RealMarketDxyClient(api_key="secret-dxy-key", http_client=http)
    result = client.fetch(now_ms=NOW)
    assert result["status"] == "valid"
    url, kwargs = http.calls[0]
    assert url == BASE_URL
    assert kwargs["params"]["symbolCode"] == "DXY"
    assert kwargs["params"]["apiKey"] == "secret-dxy-key"
    assert "secret-dxy-key" not in str(result)
    assert client.status(now_ms=NOW)["api_key_exposed"] is False


def test_cache_prevents_repeated_requests():
    http = FakeHttp()
    client = RealMarketDxyClient(api_key="x", http_client=http)
    first = client.fetch(now_ms=NOW)
    second = client.fetch(now_ms=NOW + 30_000)
    assert first["status"] == second["status"] == "valid"
    assert second["cache_hit"] is True
    assert len(http.calls) == 1


def test_wrong_symbol_fails_closed():
    body = payload()
    body["data"][0]["symbolCode"] = "EURUSD"
    result = normalize_dxy_history(body, now_ms=NOW)
    assert result["status"] == "unknown"


def test_insufficient_history_fails_closed():
    assert normalize_dxy_history(payload(10), now_ms=NOW)["status"] == "unknown"


def test_invalid_ohlc_fails_closed():
    body = payload()
    body["data"][0]["highPrice"] = 1
    assert normalize_dxy_history(body, now_ms=NOW)["status"] == "unknown"


def test_duplicate_timestamp_fails_closed():
    body = payload()
    body["data"][1]["openTime"] = body["data"][0]["openTime"]
    assert normalize_dxy_history(body, now_ms=NOW)["status"] == "unknown"


def test_stale_latest_closed_bar_fails_closed():
    old_now = NOW + 8 * 60 * 60_000
    assert normalize_dxy_history(payload(), now_ms=old_now)["status"] == "unknown"


def test_future_or_naive_timestamp_fails_closed():
    body = payload()
    body["data"][0]["openTime"] = "2026-12-05T11:00:00"
    assert normalize_dxy_history(body, now_ms=NOW)["status"] == "unknown"


def test_unauthorized_provider_response_fails_closed_and_does_not_expose_key():
    http = FakeHttp(FakeResponse(status_code=401, body={"error": "unauthorized"}))
    client = RealMarketDxyClient(api_key="secret", http_client=http)
    result = client.fetch(now_ms=NOW)
    assert result["status"] == "unknown"
    assert "secret" not in str(result)


def test_rate_limit_failure_enters_long_cooldown():
    http = FakeHttp(FakeResponse(status_code=429, body={"error": "quota"}))
    client = RealMarketDxyClient(api_key="x", http_client=http)
    first = client.fetch(now_ms=NOW)
    second = client.fetch(now_ms=NOW + 60_000)
    assert first["status"] == second["status"] == "unknown"
    assert len(http.calls) == 1
    assert client.status(now_ms=NOW)["retry_after_ms"] == NOW + 24 * 60 * 60_000
