import httpx
from datetime import datetime, timezone

from finance_calendar_client import FinanceCalendarClient, BASE_URL

NOW = int(datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)


def good_payload():
    return {
        "from": "2026-12-05", "to": "2026-12-11", "count": 0, "total": 0,
        "truncated": False, "more_on_paid_plans": 0,
        "generated_at": "2026-12-05T11:55:00Z", "events": [],
        "attribution": {"source": "Finance Calendar", "url": "https://www.financecalendar.com", "terms": "terms"},
    }


class FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = good_payload() if body is None else body

    def json(self):
        return self._body


class FakeHttp:
    def __init__(self, response=None, error=None):
        self.response = response or FakeResponse()
        self.error = error
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return self.response


def test_missing_key_fails_closed_without_http_call():
    http = FakeHttp()
    client = FinanceCalendarClient(api_key="", http_client=http)
    result = client.fetch("EURUSD", now_ms=NOW)
    assert result["status"] == "unknown"
    assert result["coverage_complete"] is False
    assert http.calls == []


def test_request_uses_header_and_bounded_utc_window():
    http = FakeHttp()
    client = FinanceCalendarClient(api_key="secret-token", http_client=http)
    result = client.fetch("EURUSD", now_ms=NOW)
    assert result["status"] == "clear"
    url, kwargs = http.calls[0]
    assert url == BASE_URL
    assert kwargs["headers"]["X-API-Key"] == "secret-token"
    assert kwargs["params"] == {"from": "2026-12-05", "to": "2026-12-11", "country": "US,GB,EU", "format": "json"}
    assert "secret-token" not in url


def test_cache_prevents_repeated_requests_and_pair_normalization():
    http = FakeHttp()
    client = FinanceCalendarClient(api_key="x", http_client=http, cache_ttl_seconds=3600)
    first = client.fetch("EURUSD", now_ms=NOW)
    second = client.fetch("GBPUSD", now_ms=NOW + 1000)
    assert first["status"] == second["status"] == "clear"
    assert len(http.calls) == 1
    assert second["client_status"] == "cache_hit"


def test_expired_cache_does_not_silently_use_stale_news():
    http = FakeHttp()
    client = FinanceCalendarClient(api_key="x", http_client=http, cache_ttl_seconds=60)
    client.fetch("EURUSD", now_ms=NOW)
    http.response = FakeResponse(status_code=503, body={"error": "unavailable"})
    result = client.fetch("EURUSD", now_ms=NOW + 61_000)
    assert result["status"] == "unknown"
    assert len(http.calls) == 2


def test_429_fails_closed_and_does_not_cache():
    http = FakeHttp(response=FakeResponse(status_code=429, body={"error": "quota"}))
    client = FinanceCalendarClient(api_key="x", http_client=http)
    result = client.fetch("EURUSD", now_ms=NOW)
    assert result["status"] == "unknown"
    assert "سهمیه" in result["reason"]
    assert client.status(now_ms=NOW)["cache_fresh"] is False


def test_auth_failure_does_not_leak_secret():
    http = FakeHttp(response=FakeResponse(status_code=401, body={"error": "bad key"}))
    client = FinanceCalendarClient(api_key="do-not-log-this", http_client=http)
    result = client.fetch("GBPUSD", now_ms=NOW)
    assert result["status"] == "unknown"
    assert "do-not-log-this" not in str(result)
    assert client.status(now_ms=NOW)["api_key_exposed"] is False


def test_invalid_json_fails_closed():
    class BadJson(FakeResponse):
        def json(self):
            raise ValueError("bad")
    client = FinanceCalendarClient(api_key="x", http_client=FakeHttp(response=BadJson()))
    assert client.fetch("EURUSD", now_ms=NOW)["status"] == "unknown"


def test_unsupported_pair_fails_closed():
    http = FakeHttp()
    client = FinanceCalendarClient(api_key="x", http_client=http)
    assert client.fetch("USDJPY", now_ms=NOW)["status"] == "unknown"
    assert http.calls == []


def test_cached_payload_is_revalidated_now_but_provider_generated_time_is_preserved():
    http = FakeHttp()
    client = FinanceCalendarClient(api_key="x", http_client=http, cache_ttl_seconds=3600)
    first = client.fetch("EURUSD", now_ms=NOW)
    second = client.fetch("EURUSD", now_ms=NOW + 60_000)
    assert second["checked_at"] == NOW + 60_000
    assert second["provider_fetched_at"] == NOW
    assert second["generated_at"] == NOW - 5 * 60_000
    assert len(http.calls) == 1


def test_429_uses_long_cooldown_and_prevents_repeated_quota_requests():
    http = FakeHttp(response=FakeResponse(status_code=429, body={"error": "quota"}))
    client = FinanceCalendarClient(api_key="x", http_client=http)
    first = client.fetch("EURUSD", now_ms=NOW)
    second = client.fetch("EURUSD", now_ms=NOW + 4 * 60_000)
    assert first["status"] == second["status"] == "unknown"
    assert len(http.calls) == 1
    assert client.status(now_ms=NOW)["retry_after_ms"] == NOW + 24 * 60 * 60_000
