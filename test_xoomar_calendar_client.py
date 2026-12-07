from datetime import datetime, timezone

from xoomar_calendar_client import XoomarCalendarClient, URL

NOW = int(datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)


class FakeResponse:
    status_code = 200
    headers = {"ETag": "test-etag"}

    def json(self):
        return {
            "updatedAt": "2026-12-07T11:55:00Z",
            "data": [{
                "eventName": "Nonfarm Payrolls",
                "scheduledAt": "2026-12-07T14:30:00Z",
                "importance": "high",
                "previous": "180K",
                "forecast": "200K",
                "actual": None,
                "source": "BLS",
            }],
        }


class FakeHttp:
    def __init__(self):
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return FakeResponse()


def test_high_impact_event_exposes_forecast_previous_and_actual():
    http = FakeHttp()
    client = XoomarCalendarClient(http_client=http)
    result = client.fetch(now_ms=NOW)
    event = result["events"][0]
    assert result["status"] == "available"
    assert event["impact"] == "high"
    assert event["currency"] == "USD"
    assert event["forecast"] == "200K"
    assert event["previous"] == "180K"
    assert event["actual"] is None
    assert http.calls[0][0] == URL
