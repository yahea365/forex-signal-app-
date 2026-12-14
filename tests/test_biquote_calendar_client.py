from biquote_calendar_client import _normalize


def test_exact_calendar_release_has_real_timestamp():
    item = _normalize({
        "id": "a:1", "currency": "USD", "importance": "high",
        "name": "CPI", "time": "2026-12-10T13:30:00Z",
        "timeMode": "exact", "actual": None, "forecast": 2.8,
    })
    assert item is not None
    assert item["event_at_ms"] == 1796909400000
    assert item["all_day"] is False
    assert item["actual"] is None


def test_date_only_release_is_kept_without_inventing_clock_time():
    item = _normalize({
        "id": "b:2", "countryCode": "EU", "importance": "medium",
        "name": "Eurogroup", "time": "2026-12-11T00:00:00Z",
        "timeMode": "date",
    })
    assert item is not None
    assert item["currency"] == "EUR"
    assert item["event_at_ms"] is None
    assert item["date_utc"] == "2026-12-11"
    assert item["all_day"] is True


def test_euro_area_member_country_maps_to_eur():
    item = _normalize({
        "countryCode": "DE", "importance": "low",
        "name": "German release", "time": "2026-12-12",
        "timeMode": "notime",
    })
    assert item is not None
    assert item["currency"] == "EUR"
    assert item["date_utc"] == "2026-12-12"


def test_japan_release_is_normalized_as_jpy():
    item = _normalize({
        "countryCode": "JP", "importance": "high",
        "name": "BoJ Interest Rate Decision", "time": "2026-12-10T00:00:00Z",
        "timeMode": "exact",
    })
    assert item is not None
    assert item["currency"] == "JPY"
    assert item["country_code"] == "JP"
    assert item["impact"] == "high"
